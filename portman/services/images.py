"""Safe image uploads: verify with Pillow, re-encode (drops EXIF/GPS), random filename."""
import io
import threading
import uuid

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 5 * 1024 * 1024
MAX_DIMENSION = 2400
_decode_lock = threading.Lock()
PROFILE_DIMENSION = 800    # photos are shown small; smaller files cost less storage traffic
PROJECT_DIMENSION = 1280
MAX_PIXELS = 16_000_000   # decode budget: bigger images are rejected before pixels are loaded
# Pillow format -> (extension, save kwargs)
FORMATS = {
    'JPEG': ('jpg', {'quality': 85, 'optimize': True}),
    'PNG': ('png', {'optimize': True}),
    'WEBP': ('webp', {'quality': 85}),
}
# Only these decoders ever run: Pillow would otherwise try every format it knows (EPS, TIFF ...).
ALLOWED_FORMATS = tuple(FORMATS)
INVALID = 'Upload a valid JPG, PNG or WebP image (max 5 MB).'


def _read(upload):
    if upload.size > MAX_BYTES:
        raise ValidationError('Image is too large (max 5 MB).', code='image_size')
    upload.seek(0)
    return upload.read(MAX_BYTES + 1)


def _open_verified(data, formats=ALLOWED_FORMATS, max_pixels=MAX_PIXELS):
    """Return (format, decoded image) or raise ValidationError."""
    try:
        probe = Image.open(io.BytesIO(data), formats=formats)
        fmt = probe.format
        if probe.width * probe.height > max_pixels:
            raise ValidationError('Image dimensions are too large.', code='image_pixels')
        probe.verify()
        img = Image.open(io.BytesIO(data), formats=formats)
        if img.width * img.height > max_pixels:
            raise ValidationError('Image dimensions are too large.', code='image_pixels')
        img.load()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValidationError(INVALID, code='image_invalid')
    if fmt not in formats:
        raise ValidationError(INVALID, code='image_format')
    return fmt, img


def _clean_copy(img, fmt, max_dimension=MAX_DIMENSION):
    """Bound the size, apply EXIF orientation, and copy pixels only (no metadata)."""
    img.thumbnail((max_dimension, max_dimension))   # first: rotating a full-size image doubles memory
    img = ImageOps.exif_transpose(img)
    if fmt == 'JPEG' and img.mode != 'RGB':
        img = img.convert('RGB')
    elif img.mode not in ('RGB', 'RGBA', 'L', 'LA'):
        img = img.convert('RGBA')
    clean = Image.new(img.mode, img.size)
    clean.paste(img)
    return clean


def process_image(upload, max_dimension=MAX_DIMENSION):
    """Validate an UploadedFile and return a re-encoded ContentFile with a random name."""
    data = _read(upload)
    with _decode_lock:   # one large picture in memory at a time
        fmt, img = _open_verified(data)
        ext, kwargs = FORMATS[fmt]
        out = io.BytesIO()
        _clean_copy(img, fmt, max_dimension).save(out, fmt, **kwargs)
    return ContentFile(out.getvalue(), name=f'{uuid.uuid4().hex}.{ext}')


PREVIEW_WIDTH = 600
PREVIEW_MAX_PIXELS = 6_000_000
PREVIEW_FORMATS = ALLOWED_FORMATS + ('GIF',)   # link previews also accept a (first-frame) GIF


def make_preview_thumbnail(data):
    """Re-encode downloaded bytes as a small WebP thumbnail (at most 600 px wide).

    Same safety as uploads: format allow-list, pixel cap before decoding, metadata dropped.
    The cap is lower and only one image is decoded at a time, so memory stays bounded.
    Raises ValidationError for anything that is not a usable image.
    """
    with _decode_lock:
        _, img = _open_verified(data, PREVIEW_FORMATS, PREVIEW_MAX_PIXELS)
        # Shrink before rotating (less memory); EXIF orientations 5-8 swap width and height.
        box = (PREVIEW_WIDTH, PREVIEW_WIDTH * 4)
        if img.getexif().get(ExifTags.Base.Orientation) in (5, 6, 7, 8):
            box = box[::-1]
        img.thumbnail(box)
        img = ImageOps.exif_transpose(img)
        img = img.convert('RGBA' if 'A' in img.getbands() or img.mode == 'P' else 'RGB')
        clean = Image.new(img.mode, img.size)
        clean.paste(img)
        out = io.BytesIO()
        clean.save(out, 'WEBP', quality=80)
    return ContentFile(out.getvalue(), name=f'{uuid.uuid4().hex}.webp')
