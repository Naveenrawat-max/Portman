"""Per-IP rate limiting on Django's cache: 5 tries per 5 minutes by default."""
import hashlib
import hmac
import logging
import time
from ipaddress import ip_address

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

DEFAULT_LIMIT = 5
DEFAULT_WINDOW = 300


def client_ip(request):
    """REMOTE_ADDR, or the Nth-from-last X-Forwarded-For entry behind trusted proxies."""
    proxies = getattr(settings, 'TRUSTED_PROXY_COUNT', 0)
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if proxies and forwarded:
        parts = [p.strip() for p in forwarded.split(',') if p.strip()]
        if len(parts) >= proxies:
            return parts[-proxies]
    return request.META.get('REMOTE_ADDR', '')


UNKNOWN_IP = 'unknown'
UNKNOWN_LIMIT = 20  # shared bucket, so allow more than a single client gets


def hit(request, key_prefix, limit=DEFAULT_LIMIT, window=DEFAULT_WINDOW):
    """Record an attempt. Returns True while the caller is within the limit."""
    ip = client_ip(request)
    try:
        ip_address(ip)
    except ValueError:
        logger.info('Unusable client IP %r; using the shared bucket', ip)
        ip = UNKNOWN_IP
        limit = max(limit, UNKNOWN_LIMIT)
    return _count(f'rl_{key_prefix}_{ip}', limit, window, f'{ip} on {key_prefix}')


def hit_user(user_id, key_prefix, limit, window):
    """Like hit() but counted per signed-in user instead of per IP."""
    return _count(f'rlu_{key_prefix}_{user_id}', limit, window, f'user {user_id} on {key_prefix}')


def hit_identifier(key_prefix, identifier, limit, window):
    """Like hit() but counted per identifier (for example a login name), stored only as a hash."""
    normalised = (identifier or '').strip().lower()
    return _count(f'rli_{key_prefix}_{_digest(normalised)}', limit, window,
                  f'identifier hash {_digest(normalised)[:8]} on {key_prefix}')


def _digest(value):
    """Keyed hash so raw IPs and login names never appear in cache keys or logs."""
    return hmac.new(f'portman-ratelimit:{settings.SECRET_KEY}'.encode(), str(value).encode(),
                    hashlib.sha256).hexdigest()[:32]


def _count(cache_key, limit, window, who):
    """Fixed window: the value is (count, deadline) so later hits never extend the window.

    DatabaseCache.incr() rewrites the row with the default timeout, which would
    shrink or reset a long window, so we store the original deadline ourselves and
    write back with only the remaining time. Not atomic across workers; a lost
    update under-counts by one at worst.
    """
    now = time.time()
    entry = cache.get(cache_key)
    if not (isinstance(entry, tuple) and len(entry) == 2 and entry[1] > now):
        cache.set(cache_key, (1, now + window), window)
        return True
    attempts, deadline = entry
    attempts += 1
    remaining = max(1, int(deadline - now + 1))
    cache.set(cache_key, (attempts, deadline), remaining)
    if attempts > limit:
        logger.warning('Rate limit exceeded for %s', who)
        return False
    return True
