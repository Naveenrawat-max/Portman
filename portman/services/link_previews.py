"""Link-preview cache: which URLs a profile uses, what we know about them, and how it is refreshed.

Page views only READ (`previews_for`, one query). Fetching happens in a small background pool after a
save, when the owner presses "Refresh previews", and in an hourly maintenance job that the web process
starts after a request (`maybe_maintain`): the images live on the web service's disk, so it must not run
anywhere else.
"""
import hashlib
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from itertools import islice
from urllib.parse import urlsplit, urlunsplit

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone

from . import images, link_fetch, ratelimit
from ..models import Certification, CustomLink, LinkPreview, Profile, Project, Publication

logger = logging.getLogger(__name__)

REFRESH_AFTER = timedelta(days=14)
UNUSED_AFTER = timedelta(days=1)   # no profile links to it any more
BACKOFF = (timedelta(hours=1), timedelta(hours=6), timedelta(hours=24), timedelta(days=7))
CLAIM_FOR = timedelta(minutes=10)
FORGET_AFTER_FAILURES = 3
NEW_URL_LIMIT = 40    # new preview URLs per user per hour; over it the link is saved without a card
NEW_URL_WINDOW = 3600
MAINTENANCE_INTERVAL = 3600
MAINTENANCE_RECHECK = 300
MAINTENANCE_BATCH = 20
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
def ensure_rows(urls, user_id=None):
    """Make sure each usable URL has a row; return the hashes that still need a first fetch.

    With `user_id`, new rows count against that user's hourly limit and the excess gets none.
    """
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
    missing = []
    # Sorted: two transactions inserting the same URLs in opposite orders would deadlock.
    for h in sorted(set(wanted) - set(existing)):
        if user_id is None or ratelimit.hit_user(user_id, 'link_preview_new', NEW_URL_LIMIT, NEW_URL_WINDOW):
            missing.append(LinkPreview(url_hash=h, url=wanted[h]))
        else:
            del wanted[h]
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
    try:
        with transaction.atomic():   # a savepoint: a failure here must not break the user's save
            user_id = instance.user_id if isinstance(instance, Profile) else instance.profile.user_id
            hashes = ensure_rows(urls, user_id)
    except Exception:
        logger.exception('Could not queue link previews')
        return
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


def _submit_call(fn, *args):
    """Queue one job. Returns False when the queue is full."""
    if not _slots.acquire(blocking=False):
        logger.info('Link-preview queue full; leaving work for later')
        return False
    try:
        _get_executor().submit(fn, *args).add_done_callback(lambda _future: _slots.release())
    except RuntimeError:   # interpreter shutting down
        _slots.release()
        return False
    return True


def _submit(hash_):
    """Queue one fetch. Returns False (row stays pending for maintenance) when the queue is full."""
    return _submit_call(_run_job, hash_)


def _run_job(hash_):
    try:
        row = LinkPreview.objects.filter(url_hash=hash_).first()
        if row is not None:
            refresh_row(row, release_connection=True)
    except Exception:
        logger.exception('Link-preview job failed')
    finally:
        connection.close()   # this thread's own connection


# --- Maintenance (inside the web process) --------------------------------------------------------
_next_maintenance = 0.0


def _run_maintenance():
    try:
        purge_unused()
        for row in due_rows(MAINTENANCE_BATCH):
            refresh_row(row, release_connection=True)
    except Exception:
        logger.exception('Link-preview maintenance failed')
    finally:
        connection.close()


def maybe_maintain():
    """Start the maintenance job at most once an hour across all workers. Never raises."""
    global _next_maintenance
    if not (getattr(settings, 'LINK_PREVIEW_BACKGROUND', False)
            and getattr(settings, 'LINK_PREVIEW_MAINTENANCE', False)):
        return False
    now = time.monotonic()
    if now < _next_maintenance:
        return False
    _next_maintenance = now + MAINTENANCE_RECHECK
    try:
        if not cache.add('link_preview_maintenance', 1, MAINTENANCE_INTERVAL):
            return False   # another worker ran it within the hour
        _next_maintenance = now + MAINTENANCE_INTERVAL
        return _submit_call(_run_maintenance)
    except Exception:
        logger.exception('Could not start link-preview maintenance')
        return False


def enqueue(hashes):
    if not getattr(settings, 'LINK_PREVIEW_BACKGROUND', False):
        return
    for h in hashes:
        if not _submit(h):
            break


def requeue_for_profile(profile):
    """Owner pressed "Refresh previews": re-queue only this profile's URLs. Returns how many."""
    urls = profile_urls(profile)
    hashes = [url_hash(n) for n in {normalize_url(u) for u in urls} if n]
    if not hashes:
        return 0
    ensure_rows(urls, profile.user_id)
    rows = LinkPreview.objects.filter(url_hash__in=hashes)
    rows.filter(status__in=[LinkPreview.FAILED, LinkPreview.BLOCKED]).update(
        status=LinkPreview.PENDING, fail_count=0)
    rows.update(next_refresh_at=None)
    transaction.on_commit(lambda: enqueue(hashes))
    return len(hashes)


# --- Refreshing ---------------------------------------------------------------------------------
def _backoff(fail_count):
    return BACKOFF[min(fail_count, len(BACKOFF)) - 1]


def _due(now):
    return Q(next_refresh_at__isnull=True) | Q(next_refresh_at__lte=now)


def refresh_row(row, release_connection=False):
    """Claim one due row, fetch its URL and store the outcome. Never raises on fetch or image errors.

    Returns False without fetching when the row is not due (another job has it). `release_connection`
    (background threads only) closes this thread's database connection for the duration of the fetch.
    """
    now = timezone.now()
    claim = now + CLAIM_FOR
    if LinkPreview.objects.filter(_due(now), pk=row.pk).update(next_refresh_at=claim) != 1:
        return False
    row = LinkPreview.objects.filter(pk=row.pk).first()
    if row is None:
        return False
    if release_connection and not connection.in_atomic_block:
        connection.close()
    try:
        result = link_fetch.fetch_preview(row.url)
    except Exception:
        logger.exception('Link-preview fetch crashed')
        result = link_fetch.PreviewResult('failed', error='crash')
    now = timezone.now()
    storage = row.image.storage
    old_image = row.image.name if row.image else ''
    new_image = ''
    changes = {'fetched_at': now}
    if result.status == LinkPreview.OK:
        changes.update(status=LinkPreview.OK, final_url=result.final_url, title=result.title,
                       description=result.description, site_name=result.site_name, fail_count=0,
                       next_refresh_at=now + REFRESH_AFTER, image='')
        if result.image_data:
            try:
                row.image.save('thumb.webp', images.make_preview_thumbnail(result.image_data), save=False)
                new_image = changes['image'] = row.image.name
            except ValidationError:
                logger.info('Link-preview image rejected')
            except Exception:   # MemoryError, a decoder bug, a full disk: keep the card, drop the picture
                logger.warning('Link-preview image failed', exc_info=True)
    else:
        failures = min(row.fail_count + 1, 1000)
        changes.update(fail_count=failures, next_refresh_at=now + _backoff(failures))
        if result.gone or failures >= FORGET_AFTER_FAILURES:
            # Do not keep showing the name and picture of a page that is no longer there.
            changes.update(status=result.status, final_url='', title='', description='', site_name='', image='')
        elif row.status != LinkPreview.OK:   # keep earlier good data through a transient failure
            changes['status'] = result.status
    # Filtered on our claim: a row deleted or claimed again meanwhile is left alone.
    if LinkPreview.objects.filter(pk=row.pk, next_refresh_at=claim).update(**changes) != 1:
        if new_image:
            storage.delete(new_image)
        return False
    if old_image and changes.get('image', old_image) != old_image:
        transaction.on_commit(lambda: storage.delete(old_image))
    return True


def referenced_hashes():
    """The hashes of every URL some profile currently uses."""
    used = set()
    for model, fields in URL_FIELDS.items():
        for field in fields:
            for value in model.objects.exclude(**{field: None}).exclude(**{field: ''}) \
                    .values_list(field, flat=True).iterator():
                normalized = normalize_url(value)
                if normalized:
                    used.add(url_hash(normalized))
    return used


def due_rows(limit, now=None):
    """Rows to refresh now: pending first, then stale or retry-due, oldest first.

    Rows nobody links to any more are skipped (purge_unused removes them).
    """
    now = now or timezone.now()
    queryset = LinkPreview.objects.filter(_due(now)).annotate(
        rank=Case(When(status=LinkPreview.PENDING, then=Value(0)), default=Value(1), output_field=IntegerField())
    ).order_by('rank', 'next_refresh_at', 'pk')
    used = referenced_hashes()
    return list(islice((row for row in queryset.iterator() if row.url_hash in used), limit))


def purge_unused(now=None):
    """Delete rows no profile has referenced for a day (and their image files). Returns the count."""
    now = now or timezone.now()
    used = list(referenced_hashes())
    for i in range(0, len(used), 500):
        LinkPreview.objects.filter(url_hash__in=used[i:i + 500]).update(last_seen_at=now)
    deleted = 0
    for row in LinkPreview.objects.filter(last_seen_at__lt=now - UNUSED_AFTER).iterator():
        row.delete()
        deleted += 1
    return deleted
