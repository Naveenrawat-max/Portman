"""Per-IP rate limiting on Django's cache: 5 tries per 5 minutes by default."""
import logging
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


def hit(request, key_prefix, limit=DEFAULT_LIMIT, window=DEFAULT_WINDOW):
    """Record an attempt. Returns True while the caller is within the limit."""
    ip = client_ip(request)
    try:
        ip_address(ip)
    except ValueError:
        logger.warning('Invalid IP address: %s', ip)
        return False
    cache_key = f'rl_{key_prefix}_{ip}'
    attempts = cache.get(cache_key, 0)
    if attempts >= limit:
        logger.warning('Rate limit exceeded for %s on %s', ip, key_prefix)
        return False
    if attempts == 0:
        cache.set(cache_key, 1, window)
    else:
        cache.incr(cache_key)
    return True
