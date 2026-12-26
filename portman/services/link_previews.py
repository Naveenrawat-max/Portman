"""Link-preview cache: which URLs a profile uses, what we know about them, and how it is refreshed.

Page views only READ (`previews_for`, one query). Fetching happens in a small background pool after a
save, in the `refresh_link_previews` command, or when the owner presses "Refresh previews".
"""
import hashlib
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone

from . import images, link_fetch
from ..models import Certification, CustomLink, LinkPreview, Profile, Project, Publication

logger = logging.getLogger(__name__)

REFRESH_AFTER = timedelta(days=14)
UNUSED_AFTER = timedelta(days=30)
BACKOFF = (timedelta(hours=1), timedelta(hours=6), timedelta(hours=24), timedelta(days=7))
MAX_URL_LENGTH = 2000
WORKERS = 2
QUEUE_LIMIT = 50   # queued + running jobs; more are dropped and stay pending for the command

URL_FIELDS = {
    Profile: ('website', 'linkedin', 'github'),
    Project: ('live_url', 'repository_url', 'video_url'),
    CustomLink: ('url',),
    Certification: ('credential_url',),
    Publication: ('link',),
}


# --- URLs ---------------------------------------------------------------------------------------
def normalize_url(url):
    """Canonical http(s) form used as the cache key, or None when it cannot be previewed."""
    if not isinstance(url, str):
        return None
    url = url.strip()
    if not url or len(url) > MAX_URL_LENGTH:
        return None
    try:
        parts = urlsplit(url)
        port = parts.port
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme.lower() not in ('http', 'https') or not host:
        return None
    scheme = parts.scheme.lower()
    host = host.lower()
    if ':' in host:
        host = f'[{host}]'
    if port and not (port == 80 and scheme == 'http') and not (port == 443 and scheme == 'https'):
        host = f'{host}:{port}'
    userinfo = f'{parts.username or ""}{":" + parts.password if parts.password else ""}@' if parts.username else ''
    return urlunsplit((scheme, userinfo + host, parts.path or '/', parts.query, ''))


def url_hash(normalized):
    return hashlib.sha256(normalized.encode()).hexdigest()


def urls_for(obj):
    """The raw URL values of one saved object (profile, project, link ...)."""
    return [v for f in URL_FIELDS.get(type(obj), ()) if (v := getattr(obj, f, None))]


def urls_from(objects):
    """Raw URL values of already-loaded objects (no queries)."""
    return [url for obj in objects for url in urls_for(obj)]


def profile_urls(profile):
    """Every URL a profile currently uses, read fresh from the database."""
    urls = urls_for(profile)
    for model, related in ((Project, 'projects'), (CustomLink, 'links'),
                           (Certification, 'certifications'), (Publication, 'publications')):
        for field in URL_FIELDS[model]:
            urls += [v for v in model.objects.filter(profile=profile).values_list(field, flat=True) if v]
    return urls


# --- Reading (page views) -----------------------------------------------------------------------
def previews_for(urls):
    """{raw url: LinkPreview} for the URLs that have a cached row. One query, none when empty."""
    wanted = {}
    for raw in urls:
        normalized = normalize_url(raw)
        if normalized:
            wanted[raw] = url_hash(normalized)
    if not wanted:
        return {}
    rows = {row.url_hash: row for row in LinkPreview.objects.filter(url_hash__in=set(wanted.values()))}
    return {raw: rows[h] for raw, h in wanted.items() if h in rows}


# --- Creating rows and queueing -----------------------------------------------------------------
def ensure_rows(urls):
    """Make sure each usable URL has a row; return the hashes that still need a first fetch."""
    wanted = {}
    for raw in urls:
        normalized = normalize_url(raw)
        if normalized:
            wanted[url_hash(normalized)] = normalized
    if not wanted:
        return []
    existing = {r.url_hash: r.status for r in LinkPreview.objects.filter(url_hash__in=wanted)}
    LinkPreview.objects.filter(url_hash__in=wanted, last_seen_at__lt=timezone.now() - timedelta(hours=12)) \
        .update(last_seen_at=timezone.now())
    missing = [LinkPreview(url_hash=h, url=u) for h, u in wanted.items() if h not in existing]
    if missing:
        LinkPreview.objects.bulk_create(missing, ignore_conflicts=True)
    return [h for h in wanted if h not in existing or existing[h] == LinkPreview.PENDING]


def on_saved(instance, update_fields=None):
    """post_save hook: create pending rows now, queue fetching once the transaction commits."""
    fields = URL_FIELDS.get(type(instance))
    if not fields or (update_fields is not None and not set(update_fields) & set(fields)):
        return
    urls = urls_for(instance)
    if not urls:
        return
    hashes = ensure_rows(urls)
    if hashes:
        transaction.on_commit(lambda: enqueue(hashes))


_executor = None
_executor_lock = threading.Lock()
_slots = threading.BoundedSemaphore(QUEUE_LIMIT)


def _get_executor():
    global _executor
    with _executor_lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix='link-preview')
        return _executor


def _submit(hash_):
    """Queue one fetch. Returns False (row stays pending for the command) when the queue is full."""
    if not _slots.acquire(blocking=False):
        logger.info('Link-preview queue full; leaving a row pending')
        return False
    try:
        _get_executor().submit(_run_job, hash_).add_done_callback(lambda _future: _slots.release())
    except RuntimeError:   # interpreter shutting down
        _slots.release()
        return False
    return True


def _run_job(hash_):
    try:
        row = LinkPreview.objects.filter(url_hash=hash_).first()
        if row is not None:
            refresh_row(row)
    except Exception:
        logger.exception('Link-preview job failed')
    finally:
        connection.close()   # this thread's own connection


def enqueue(hashes):
    if not getattr(settings, 'LINK_PREVIEW_BACKGROUND', False):
        return
    for h in hashes:
        if not _submit(h):
            break


def requeue_for_profile(profile):
    """Owner pressed "Refresh previews": re-queue only this profile's URLs. Returns how many."""
    hashes = [url_hash(n) for n in {normalize_url(u) for u in profile_urls(profile)} if n]
    if not hashes:
        return 0
    ensure_rows(profile_urls(profile))
    rows = LinkPreview.objects.filter(url_hash__in=hashes)
    rows.filter(status__in=[LinkPreview.FAILED, LinkPreview.BLOCKED]).update(
        status=LinkPreview.PENDING, fail_count=0)
    rows.update(next_refresh_at=None)
    transaction.on_commit(lambda: enqueue(hashes))
    return len(hashes)


# --- Refreshing ---------------------------------------------------------------------------------
def _backoff(fail_count):
    return BACKOFF[min(fail_count, len(BACKOFF)) - 1]


def refresh_row(row):
    """Fetch one URL and store the outcome. Never raises."""
    try:
        result = link_fetch.fetch_preview(row.url)
    except Exception:
        logger.exception('Link-preview fetch crashed')
        result = link_fetch.PreviewResult('failed', error='crash')
    now = timezone.now()
    row.fetched_at = now
    old_image = row.image.name if row.image else ''
    if result.status == LinkPreview.OK:
        row.status = LinkPreview.OK
        row.final_url, row.title = result.final_url, result.title
        row.description, row.site_name = result.description, result.site_name
        row.fail_count = 0
        row.next_refresh_at = now + REFRESH_AFTER
        row.image = ''
        if result.image_data:
            try:
                row.image.save('thumb.webp', images.make_preview_thumbnail(result.image_data), save=False)
            except (ValidationError, OSError, ValueError):
                logger.info('Link-preview image rejected')
    else:
        row.fail_count += 1
        row.next_refresh_at = now + _backoff(row.fail_count)
        if row.status != LinkPreview.OK:   # keep earlier good data through a transient failure
            row.status = result.status
        old_image = ''
    row.save()
    if old_image and old_image != (row.image.name if row.image else ''):
        storage = row.image.storage
        transaction.on_commit(lambda: storage.delete(old_image))


def due_rows(limit, now=None):
    """Rows to refresh now: pending first, then stale or retry-due, oldest first."""
    now = now or timezone.now()
    return list(LinkPreview.objects.filter(
        Q(status=LinkPreview.PENDING) | Q(next_refresh_at__isnull=True) | Q(next_refresh_at__lte=now)
    ).annotate(
        rank=Case(When(status=LinkPreview.PENDING, then=Value(0)), default=Value(1), output_field=IntegerField())
    ).order_by('rank', 'next_refresh_at', 'pk')[:limit])


def purge_unused(now=None):
    """Delete rows no profile has referenced for 30 days (and their image files). Returns the count."""
    now = now or timezone.now()
    used = set()
    for model, fields in URL_FIELDS.items():
        for field in fields:
            for value in model.objects.exclude(**{field: None}).exclude(**{field: ''}) \
                    .values_list(field, flat=True).iterator():
                normalized = normalize_url(value)
                if normalized:
                    used.add(url_hash(normalized))
    used = list(used)
    for i in range(0, len(used), 500):
        LinkPreview.objects.filter(url_hash__in=used[i:i + 500]).update(last_seen_at=now)
    deleted = 0
    for row in LinkPreview.objects.filter(last_seen_at__lt=now - UNUSED_AFTER).iterator():
        row.delete()
        deleted += 1
    return deleted
