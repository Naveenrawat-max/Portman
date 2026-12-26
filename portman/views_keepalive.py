"""`/tasks/keepalive`: database activity for the free plan, plus the daily cleanups.

Called by an outside scheduler with `Authorization: Bearer <CRON_TOKEN>`. The answer is a few
bytes and the database work is one single-row query, to stay far inside the egress quota.
"""
import hmac
import logging
from io import StringIO

from django.conf import settings
from django.core.cache import cache
from django.core.management import call_command
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt

from .models import Profile

logger = logging.getLogger(__name__)

MIN_TOKEN_LENGTH = 20
CLEANUPS = ('purge_view_hashes', 'clearsessions', 'purge_cache', 'retry_deletions')
DONE_KEY, RUNNING_KEY = 'keepalive:cleanups-done', 'keepalive:cleanups-running'
CLEANUP_EVERY = 20 * 3600
RUNNING_FOR = 600


def _authorized(request):
    token = settings.CRON_TOKEN
    if len(token) < MIN_TOKEN_LENGTH:
        return False
    sent = request.META.get('HTTP_AUTHORIZATION', '')
    return hmac.compare_digest(sent.encode(), f'Bearer {token}'.encode())


def _text(body, status=200):
    response = HttpResponse(body, status=status, content_type='text/plain; charset=utf-8')
    response['Cache-Control'] = 'no-store'
    return response


def touch_database():
    list(Profile.objects.values_list('pk', flat=True)[:1])


def run_due_cleanups():
    """Run the cleanups unless they all succeeded in the last 20 hours. False = try again."""
    if cache.get(DONE_KEY):
        return True
    if not cache.add(RUNNING_KEY, 1, RUNNING_FOR):
        # Another call is running them. No key means the cache refused the write instead.
        return bool(cache.get(RUNNING_KEY))
    ok = True
    try:
        for name in CLEANUPS:
            try:
                call_command(name, stdout=StringIO())
            except Exception:
                logger.exception('Scheduled cleanup %s failed', name)
                ok = False
        if ok:
            cache.set(DONE_KEY, 1, CLEANUP_EVERY)
    finally:
        cache.delete(RUNNING_KEY)
    return ok


@csrf_exempt
def keepalive(request):
    if not _authorized(request):
        return _text('not found', 404)
    if request.method not in ('GET', 'POST'):
        response = _text('', 405)
        response['Allow'] = 'GET, POST'
        return response
    try:
        touch_database()
        cleaned = run_due_cleanups()
    except Exception:
        logger.exception('Keep-alive could not reach the database')
        return _text('database unavailable', 503)
    return _text('ok') if cleaned else _text('cleanup failed', 503)
