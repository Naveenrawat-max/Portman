"""Anonymous profile view counting.

A visitor is a salted hash of (day, IP, user agent). The hash rows exist only to
stop double counting within a day and are purged after 24 hours; the totals live
in DailyViewCount. Raw IPs are never stored.
"""
import datetime
import hashlib
import hmac
import logging
import re

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import DateTimeField, F, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from portman.models import DailyViewCount, ProfileView, ShareLink, ShareLinkOpen

from . import ratelimit

logger = logging.getLogger(__name__)

BOT_RE = re.compile(
    r'bot|crawl|spider|slackbot|slack-imgproxy|facebookexternalhit|facebot|preview|fetch|curl|wget|'
    r'python|httpclient|monitor|headless|scrape|embedly|whatsapp|pinterest/|linkedinbot|twitterbot',
    re.IGNORECASE)
HASH_TTL = datetime.timedelta(hours=24)
PURGE_EVERY = 3600
PURGE_CACHE_KEY = 'views:hash-purge'


def is_bot(user_agent):
    return not user_agent or bool(BOT_RE.search(user_agent))


def _salt():
    return hashlib.sha256(f'portman-views:{settings.SECRET_KEY}'.encode()).digest()


def visitor_hash(ip, user_agent, day):
    message = f'{day.isoformat()}|{ip}|{user_agent}'.encode()
    return hmac.new(_salt(), message, hashlib.sha256).hexdigest()


def _visitor_today(request, today):
    """(day, hash) for a countable request (a human GET), else None."""
    if request.method != 'GET':
        return None
    agent = request.META.get('HTTP_USER_AGENT', '')
    if is_bot(agent):
        return None
    today = today or timezone.localdate()
    _purge_if_due()
    return today, visitor_hash(ratelimit.client_ip(request), agent, today)


def record_view(profile, request, today=None):
    """Count this request if it is a new human visitor today. Returns True when counted."""
    visitor = _visitor_today(request, today)
    if visitor is None:
        return False
    today, digest = visitor
    try:
        with transaction.atomic():
            ProfileView.objects.create(profile=profile, day=today, visitor_hash=digest)
            _increment(profile, today)
    except IntegrityError:
        return False
    return True


def record_open(link, request, today=None):
    """Note a visit through a private link, once per visitor per day. Returns True when counted."""
    visitor = _visitor_today(request, today)
    if visitor is None:
        return False
    today, digest = visitor
    now = timezone.now()
    try:
        with transaction.atomic():
            ShareLinkOpen.objects.create(link=link, day=today, visitor_hash=digest, opened_at=now)
            ShareLink.objects.filter(pk=link.pk).update(
                open_count=F('open_count') + 1, last_opened_at=now,
                first_opened_at=Coalesce('first_opened_at', Value(now, output_field=DateTimeField())))
    except IntegrityError:
        return False
    return True


def _purge_if_due():
    """Delete expired hashes at most once an hour (cache.add is the guard); never breaks counting."""
    try:
        if cache.add(PURGE_CACHE_KEY, 1, PURGE_EVERY):
            purge_old_hashes()
    except Exception:
        logger.exception('Opportunistic view-hash purge failed')


def _increment(profile, day):
    updated = DailyViewCount.objects.filter(profile=profile, day=day).update(count=F('count') + 1)
    if not updated:
        DailyViewCount.objects.create(profile=profile, day=day, count=1)


def safe_record_view(profile, request):
    """Never let counting break the page."""
    try:
        return record_view(profile, request)
    except Exception:
        logger.exception('View counting failed for profile %s', profile.pk)
        return False


def safe_record_open(link, request):
    """Never let open tracking break the page."""
    try:
        return record_open(link, request)
    except Exception:
        logger.exception('Open tracking failed for share link %s', link.pk)
        return False


def purge_old_hashes(now=None):
    cutoff = (now or timezone.now()) - HASH_TTL
    views, _ = ProfileView.objects.filter(created_at__lt=cutoff).delete()
    opens, _ = ShareLinkOpen.objects.filter(opened_at__lt=cutoff).delete()
    return views + opens


def summary(profile, today=None):
    """Views in the last 7 days and 30 days, today included."""
    today = today or timezone.localdate()
    rows = DailyViewCount.objects.filter(profile=profile)

    def total(days):
        start = today - datetime.timedelta(days=days - 1)
        return rows.filter(day__gte=start, day__lte=today).aggregate(t=Sum('count'))['t'] or 0
    return {'week': total(7), 'month': total(30)}
