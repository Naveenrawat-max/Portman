"""Resume PDF export: options, data selection and rendering with xhtml2pdf.

`build_resume_pdf(profile, options)` returns real, selectable-text PDF bytes using only
built-in fonts. No remote fetching: `link_callback` resolves local MEDIA/STATIC files only, enforced by a strict resource policy.
"""
import io
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from django.conf import settings
from django.template.loader import render_to_string
from PIL import Image
from xhtml2pdf import pisa
from xhtml2pdf.config.resources import ResourceAccessPolicy

from . import media
from ..sections import SECTIONS
from .images import ALLOWED_FORMATS, MAX_PIXELS

TEMPLATES = ('classic', 'modern', 'compact')
PAGE_SIZES = {'a4': 'A4', 'letter': 'letter'}
SUMMARY = 'summary'
SECTION_KEYS = (SUMMARY,) + tuple(s.key for s in SECTIONS)
SIDEBAR_KEYS = ('skill', 'technology', 'language', 'link')   # modern template: shown in the left column


PHOTO_TEMPLATES = ('classic', 'modern')
PHOTO_BOX = 80   # longest side of the photo on the page

FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'fonts')
FONT_URL_PREFIX = '/_pdf_fonts/'
FONT_FILES = ('DejaVuSans.ttf', 'DejaVuSans-Bold.ttf')   # bundled, see fonts/LICENSE-DejaVu.txt


class PdfError(Exception):
    """Rendering failed."""


class PdfTooLarge(PdfError):
    """The selected text is over the render budget; nothing was rendered."""


MAX_TOTAL_CHARS = 100_000   # all selected text; rendering time grows faster than linearly
MAX_TOTAL_LINES = 2_000


@dataclass
class ExportOptions:
    template: str = 'classic'
    page_size: str = 'a4'
    sections: tuple = SECTION_KEYS
    # section key -> set of selected entry ids; a key that is absent means "all entries"
    entries: dict = field(default_factory=dict)
    include_email: bool = False
    include_phone: bool = False
    include_photo: bool = False   # only the PHOTO_TEMPLATES show it

    def __post_init__(self):
        if self.template not in TEMPLATES:
            raise ValueError(f'Unknown template {self.template!r}')
        if self.page_size not in PAGE_SIZES:
            raise ValueError(f'Unknown page size {self.page_size!r}')
        unknown = set(self.sections) - set(SECTION_KEYS)
        if unknown:
            raise ValueError(f'Unknown sections: {sorted(unknown)}')


def _items(section, profile, options):
    items = list(section.items(profile))   # already scoped to this profile
    chosen = options.entries.get(section.key)
    if chosen is not None:
        items = [i for i in items if i.pk in chosen]
    return items


def selected_sections(profile, options):
    """[(key, title, items)] in display order, skipping unticked and empty sections."""
    result = []
    if SUMMARY in options.sections and profile.bio:
        result.append((SUMMARY, 'Summary', [profile.bio]))
    for section in SECTIONS:
        if section.key not in options.sections:
            continue
        items = _items(section, profile, options)
        if items:
            result.append((section.key, section.title, items))
    return result


def profile_url(profile):
    return f'{settings.SITE_URL}/{profile.username}/'


def _photo(profile, options):
    """{'url', 'width', 'height'} of the local profile picture, or None.

    A missing or unreadable file is left out so that it cannot fail the export.
    """
    if not (options.include_photo and options.template in PHOTO_TEMPLATES
            and profile.profile_picture):
        return None
    picture = profile.profile_picture
    if media.is_local(picture):
        url = picture.url
        path = link_callback(url, '')
    else:
        url = media.CACHE_URL + quote(picture.name)
        path = media.local_path(picture)
    if path is None:
        return None
    try:
        with Image.open(path, formats=ALLOWED_FORMATS) as img:
            if img.width * img.height > MAX_PIXELS:
                return None
            img.load()
            width, height = img.size
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None
    scale = PHOTO_BOX / max(width, height)
    return {'url': url, 'width': max(1, round(width * scale)), 'height': max(1, round(height * scale))}


def build_context(profile, options):
    sections = selected_sections(profile, options)
    user = profile.user
    contact = []
    if profile.location:
        contact.append(profile.location)
    if options.include_email and user.email:
        contact.append(user.email)
    if options.include_phone and profile.phone_number:
        contact.append(profile.phone_number)
    web = [u for u in (profile.website, profile.linkedin, profile.github) if u]
    return {
        'profile': profile,
        'name': user.get_full_name() or profile.username,
        'contact': contact,
        'photo': _photo(profile, options),
        'web': web,
        'sections': sections,
        'sidebar_sections': [s for s in sections if s[0] in SIDEBAR_KEYS],
        'main_sections': [s for s in sections if s[0] not in SIDEBAR_KEYS],
        'wrap_at': 0,   # >0 breaks long links into lines of that many characters (narrow columns)
        'page_size': PAGE_SIZES[options.page_size],
        'profile_url': profile_url(profile),
    }


def _within(path, root):
    root = os.path.realpath(root)
    return os.path.commonpath([root, path]) == root


def link_callback(uri, rel):
    """Map a resource URI to a local file under MEDIA_ROOT or STATIC_ROOT, else None."""
    parsed = urlparse(str(uri))
    if parsed.path.startswith(FONT_URL_PREFIX) and not parsed.scheme and not parsed.netloc:
        name = unquote(parsed.path[len(FONT_URL_PREFIX):])
        if name in FONT_FILES:
            return os.path.join(FONT_DIR, name)
        return None
    if parsed.scheme or parsed.netloc or str(uri).startswith('//'):
        return None
    path = unquote(parsed.path)
    for url, root in (('/' + settings.MEDIA_URL.strip('/') + '/', settings.MEDIA_ROOT),
                      ('/' + settings.STATIC_URL.strip('/') + '/', settings.STATIC_ROOT),
                      (media.CACHE_URL, settings.MEDIA_CACHE_ROOT)):
        if root and path.startswith(url):
            candidate = os.path.realpath(os.path.join(root, path[len(url):]))
            if _within(candidate, root) and os.path.isfile(candidate):
                return candidate
    return None


def resource_policy():
    """Strict policy: no network, local reads only inside the font, media and static folders."""
    roots = [Path(FONT_DIR)] + [Path(r) for r in (settings.MEDIA_ROOT, settings.STATIC_ROOT,
                                               settings.MEDIA_CACHE_ROOT) if r]
    return ResourceAccessPolicy(allow_remote=False, allow_private_networks=False, base_dir=roots[0],
                                extra_roots=tuple(roots[1:]), allow_local_outside_base=False)


def _texts(item):
    if isinstance(item, str):
        yield item
        return
    for fld in item._meta.concrete_fields:
        value = getattr(item, fld.attname, None)
        if isinstance(value, str):
            yield value


def check_budget(sections):
    """Refuse oversized selections before rendering. Also covers rows saved before the caps."""
    chars = lines = 0
    for _key, _title, items in sections:
        for item in items:
            for text in _texts(item):
                chars += len(text)
                lines += text.count('\n') + 1
    if chars > MAX_TOTAL_CHARS or lines > MAX_TOTAL_LINES:
        raise PdfTooLarge(
            'The selected content is too long to export. Untick some sections or entries, '
            'or shorten long descriptions, and try again.')


def build_resume_pdf(profile, options):
    context = build_context(profile, options)
    check_budget(context['sections'])
    html = render_to_string(f'pdf/{options.template}.html', context)
    out = io.BytesIO()
    try:
        result = pisa.CreatePDF(html, dest=out, encoding='utf-8', link_callback=link_callback,
                                resource_policy=resource_policy())
    except Exception as exc:   # renderer bugs must not become a raw 500
        raise PdfError('Could not build the PDF') from exc
    if result.err:
        raise PdfError('Could not build the PDF')
    return out.getvalue()
