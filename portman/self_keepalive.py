"""A timer inside the web process that keeps a free Render service and Supabase project awake.

Every 5 minutes it requests the public /healthz, which Render counts as a visit; every 8 hours it
runs the small database task. It only runs on Render, in one worker (chosen with a file lock, not
the database). It cannot wake a service that is already asleep or stopped: nothing inside it runs
then. Switch it off with KEEPALIVE_SELF=false.
"""
import logging
import os
import threading
import time
import urllib.request

from django.conf import settings
from django.core.cache import cache
from django.db import connections

try:
    import fcntl
except ImportError:   # Windows: only ever a development machine
    fcntl = None

logger = logging.getLogger(__name__)

PING_EVERY = 5 * 60         # Render sleeps after 15 minutes: two missed calls still leave it awake
FIRST_AFTER = 30
DATABASE_EVERY = 8 * 3600   # Supabase: "a few requests a day"
LOCK_FILE = '/tmp/portman-keepalive.lock'
DONE_KEY = 'keepalive:self-database'


def target_url():
    """The public address to ping, or None where the timer must not run."""
    if (settings.TESTING or settings.DEBUG or not settings.KEEPALIVE_SELF or fcntl is None
            or os.environ.get('RENDER') != 'true'):
        return None
    base = (os.environ.get('RENDER_EXTERNAL_URL') or settings.SITE_URL).rstrip('/')
    return f'{base}/healthz' if base.startswith('https://') else None


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def ping(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'portman-keepalive'})
    with urllib.request.build_opener(_NoRedirects).open(request, timeout=30) as response:
        response.read(16)


def database_task():
    from . import views_keepalive   # imports models, so only once Django is ready
    try:
        # Kept in the database cache, so a service that restarts often still runs this 3 times a day.
        if cache.get(DONE_KEY):
            return
        views_keepalive.touch_database()
        if not views_keepalive.run_due_cleanups():
            raise RuntimeError('a cleanup failed')
        cache.set(DONE_KEY, 1, DATABASE_EVERY - PING_EVERY)
    finally:
        connections.close_all()   # do not hold a pooler connection for hours


class Timer:
    def __init__(self, url, lock_file=LOCK_FILE):
        self.url, self.lock_file = url, lock_file
        self._lock = None
        self._next_database = 0

    def is_leader(self):
        """True in the one worker holding the lock. The lock is freed when that process ends."""
        if self._lock is None:
            handle = open(self.lock_file, 'a')
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                handle.close()
                return False
            self._lock = handle
        return True

    def release(self):
        if self._lock is not None:
            self._lock.close()
            self._lock = None

    def tick(self, now):
        try:
            if not self.is_leader():
                return
        except OSError:
            logger.warning('Keep-alive lock is not available', exc_info=True)
            return
        try:
            ping(self.url)
        except Exception as exc:
            logger.warning('Keep-alive ping failed: %s', type(exc).__name__)
        if now >= self._next_database:
            try:
                database_task()
            except Exception:
                logger.warning('Keep-alive database task failed', exc_info=True)
            else:
                self._next_database = now + DATABASE_EVERY
                logger.info('Keep-alive database task done')

    def run(self):
        time.sleep(FIRST_AFTER)
        while True:
            self.tick(time.monotonic())
            time.sleep(PING_EVERY)


def start():
    """Called once per web process from wsgi.py. Returns whether a timer was started."""
    url = target_url()
    if url is None:
        return False
    threading.Thread(target=Timer(url).run, name='keepalive', daemon=True).start()
    logger.info('Keep-alive timer started for %s', url)
    return True
