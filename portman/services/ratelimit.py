"""Rate limiting on Django's cache: 5 tries per 5 minutes by default (per IP, user or identifier)."""
import hashlib
import hmac
import logging
import threading
import time
from contextlib import contextmanager
from ipaddress import ip_address, ip_network

from django.conf import settings
from django.core.cache import DEFAULT_CACHE_ALIAS, cache, caches
from django.core.cache.backends.db import DatabaseCache
from django.db import connections, router, transaction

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


def _bucket(ip):
    """What a client is counted as: the address, or the whole /64 for IPv6.

    One ordinary IPv6 connection owns a whole /64, so counting single addresses would let
    a client rotate through them to dodge every per-IP limit."""
    address = ip_address(ip)
    if address.version == 6:
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        return str(ip_network(f'{address}/64', strict=False).network_address) + '/64'
    return str(address)


def hit(request, key_prefix, limit=DEFAULT_LIMIT, window=DEFAULT_WINDOW):
    """Record an attempt. Returns True while the caller is within the limit."""
    ip = client_ip(request)
    try:
        bucket = _bucket(ip)
    except ValueError:
        logger.info('Unusable client IP; using the shared bucket')
        bucket = UNKNOWN_IP
        limit = max(limit, UNKNOWN_LIMIT)
    digest = _digest(bucket)
    # Only a keyed hash of the address is stored or logged, never the address itself.
    return _count(f'rl_{key_prefix}_{digest}', limit, window, f'client {digest[:8]} on {key_prefix}')


def hit_user(user_id, key_prefix, limit, window):
    """Like hit() but counted per signed-in user instead of per IP."""
    return _count(f'rlu_{key_prefix}_{user_id}', limit, window, f'user {user_id} on {key_prefix}')


def hit_identifier(key_prefix, identifier, limit, window):
    """Like hit() but counted per identifier (for example a login name), stored only as a hash."""
    digest = _digest((identifier or '').strip().lower())
    return _count(f'rli_{key_prefix}_{digest}', limit, window,
                  f'identifier {digest[:8]} on {key_prefix}')


def _digest(value):
    """Keyed hash so raw IPs and login names never appear in cache keys or logs."""
    return hmac.new(f'portman-ratelimit:{settings.SECRET_KEY}'.encode(), str(value).encode(),
                    hashlib.sha256).hexdigest()[:32]


_local_lock = threading.Lock()   # serialises the read-modify-write for in-process caches


def _database_cache():
    """The default cache backend if it is a DatabaseCache, else None (cache itself is a proxy)."""
    backend = caches[DEFAULT_CACHE_ALIAS]
    return backend if isinstance(backend, DatabaseCache) else None


@contextmanager
def _serialised(cache_key):
    """Make read-modify-write on one counter exclusive.

    DatabaseCache: lock the counter's row (SELECT ... FOR UPDATE) inside a transaction, so
    workers on separate connections queue up instead of overwriting each other's count. SQLite
    has no row locks, but it allows one writer at a time anyway. Other caches (LocMem, used in
    tests and single-process runs): a process-wide lock. A missing row cannot be locked; its
    creation is made atomic by cache.add() instead (see _count_once).

    Yields True when exclusive access is held. It yields False when there was no row to lock
    yet: the caller must then not trust a row that appears afterwards (another worker may have
    just committed it, and we never locked it) and retries instead.
    """
    backend = _database_cache()
    if backend is None:
        with _local_lock:
            yield True
        return
    db = router.db_for_write(backend.cache_model_class)
    connection = connections[db]
    with transaction.atomic(using=db):
        locked = True
        if connection.features.has_select_for_update:
            table = connection.ops.quote_name(backend._table)
            with connection.cursor() as cursor:
                cursor.execute(f'SELECT 1 FROM {table} WHERE cache_key = %s FOR UPDATE',
                               [backend.make_and_validate_key(cache_key)])
                locked = cursor.fetchone() is not None
        yield locked


def _count(cache_key, limit, window, who):
    """Fixed window: the value is (count, deadline) so later hits never extend the window.

    DatabaseCache.incr() rewrites the row with the default timeout, which would shrink or
    reset a long window, so we store the original deadline ourselves and write back with only
    the remaining time. The whole read-modify-write runs under _serialised().
    """
    for _ in range(5):
        outcome = _count_once(cache_key, limit, window, who)
        if outcome is not None:
            return outcome
    return True   # lost the race five times: fail open rather than block a visitor


def _count_once(cache_key, limit, window, who):
    now = time.time()
    with _serialised(cache_key) as locked:
        entry = cache.get(cache_key)
        if entry is not None and not locked:
            return None   # the row appeared after our lock attempt: retry so that we lock it
        if entry is None:
            # add() is atomic, so of several workers creating the same counter only one wins.
            return True if cache.add(cache_key, (1, now + window), window) else None
        if not (isinstance(entry, tuple) and len(entry) == 2 and entry[1] > now):
            cache.set(cache_key, (1, now + window), window)   # window over: start a new one
            return True
        attempts, deadline = entry
        attempts += 1
        remaining = max(1, int(deadline - now + 1))
        cache.set(cache_key, (attempts, deadline), remaining)
    if attempts > limit:
        logger.warning('Rate limit exceeded for %s', who)
        return False
    return True
