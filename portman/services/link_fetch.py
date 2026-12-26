"""SSRF-safe fetcher for link previews.

A candidate controls the URLs we fetch, so every guarantee here is about not being turned into a
proxy for the server's own network:

* only http/https, only ports 80/443, no user:password in the URL;
* the hostname is resolved once and EVERY answer must be a globally routable address;
* the connection is pinned to the validated address (TLS still verifies the original hostname),
  so a second DNS answer cannot redirect us afterwards (DNS rebinding);
* redirects are followed by hand, at most 3, and each hop is validated again;
* our own site (SITE_URL, ALLOWED_HOSTS) is never fetched;
* hard caps on wall-clock time (about 6 s, enforced by shutting the socket down), HTML (512 KB, and we stop at </head>) and images (2 MB);
* only text/html and a short list of image types are read; compressed bodies are refused
  (we ask for `identity`), so a zip bomb cannot expand past the caps;
* no cookies, no credentials, a fixed User-Agent, and nothing about the user or the profile.

`fetch_preview()` never raises: problems come back as `status` 'failed' or 'blocked'.
"""
import codecs
import json
import ipaddress
import logging
import re
import socket
import threading
import time
import unicodedata
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

from . import video

logger = logging.getLogger(__name__)

USER_AGENT = 'PortmanLinkPreview/1.0'
MAX_REDIRECTS = 3
TOTAL_DEADLINE = 6.0      # seconds for the page and its image together
CONNECT_TIMEOUT = 3.0
READ_TIMEOUT = 3.0
MAX_HTML = 512 * 1024
MAX_OEMBED = 64 * 1024
OEMBED = (   # player URL prefix (from services/video.py) -> oEmbed endpoint
    ('https://www.youtube-nocookie.com/', 'https://www.youtube.com/oembed?format=json&url='),
    ('https://player.vimeo.com/', 'https://vimeo.com/api/oembed.json?url='),
)
MAX_IMAGE = 2 * 1024 * 1024
CHUNK = 8192
ALLOWED_PORTS = (80, 443)
PAGE_TYPES = ('text/html', 'application/xhtml+xml')
IMAGE_TYPES = ('image/jpeg', 'image/png', 'image/webp', 'image/gif')
BLOCKED_STATUS = (401, 403, 429, 451, 999)   # the site refuses bots (LinkedIn answers 999)
MAX_TITLE, MAX_DESCRIPTION, MAX_SITE_NAME, MAX_URL = 300, 500, 100, 2000

# Not covered by `is_global` on every Python version, and never a real web server for us.
_EXTRA_BLOCKED = tuple(ipaddress.ip_network(n) for n in (
    '64:ff9b::/96',    # NAT64: embeds an IPv4 address (possibly a private one)
    '64:ff9b:1::/48',
    '2002::/16',       # 6to4
    '2001::/32',       # Teredo
    '::ffff:0:0/96',   # IPv4-mapped
    '100.64.0.0/10',   # carrier-grade NAT
    'fec0::/10',       # deprecated site-local IPv6
    '192.88.99.0/24',  # 6to4 relay anycast
    '168.63.129.16/32',  # Azure's internal platform address
))
_LOCAL_SUFFIXES = ('.localhost', '.local', '.internal', '.localdomain', '.lan', '.home.arpa')
# A host made only of digits, dots and 0x-hex parts is an (obfuscated) IP address, not a name.
_NUMERIC_HOST = re.compile(r'^(0x[0-9a-f]*|\d+)(\.(0x[0-9a-f]*|\d+))*\.?$', re.I)


class FetchError(Exception):
    status = 'failed'


class Blocked(FetchError):
    status = 'blocked'


class Gone(FetchError):
    gone = True


class OwnHost(Blocked):
    gone = True


# Only these codecs ever decode a page: the page names its charset, and some Python codecs
# (punycode, idna ...) take seconds of CPU on a few hundred KB.
_CHARSETS = frozenset(
    ['utf-8', 'ascii', 'shift_jis', 'cp932', 'euc_jp', 'iso2022_jp', 'euc_kr', 'cp949', 'gb2312', 'gbk',
     'gb18030', 'big5', 'big5hkscs', 'cp950', 'koi8-r', 'koi8-u', 'cp874', 'tis-620']
    + [f'iso8859-{n}' for n in range(1, 17)] + [f'cp125{n}' for n in range(9)])


@dataclass(frozen=True)
class Target:
    scheme: str
    host: str          # ASCII hostname, used for the Host header and TLS verification
    port: int | None   # None = the scheme's default
    ip: str            # the validated address we connect to
    path_query: str
    url: str


@dataclass
class PreviewResult:
    status: str
    final_url: str = ''
    title: str = ''
    description: str = ''
    site_name: str = ''
    image_data: bytes | None = None
    error: str = ''
    gone: bool = False   # the page says it no longer exists (or is ours): forget it


# --- URL validation -----------------------------------------------------------------------------
def _is_public(address):
    ip = ipaddress.ip_address(address.split('%')[0])
    if ip.version == 6 and ip.ipv4_mapped is not None:
        return False
    if (ip.is_multicast or ip.is_reserved or ip.is_unspecified or ip.is_loopback or ip.is_link_local
            or ip.is_private):
        return False
    return ip.is_global and not any(ip in net for net in _EXTRA_BLOCKED)


def _resolve(host, port):
    """Resolve `host`; every answer must be public. Returns the address to pin."""
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not _is_public(str(literal)):
            raise Blocked('address is not public')
        return str(literal)
    try:
        answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError) as exc:
        raise FetchError('host did not resolve') from exc
    addresses = [a[4][0] for a in answers]
    if not addresses:
        raise FetchError('host did not resolve')
    for address in addresses:
        try:
            public = _is_public(address)
        except ValueError:
            public = False
        if not public:
            raise Blocked('host resolves to a non-public address')
    return addresses[0].split('%')[0]


def _is_own_host(host):
    """Whether `host` is this site itself (SITE_URL or ALLOWED_HOSTS)."""
    own = [urlsplit(getattr(settings, 'SITE_URL', '')).hostname or '', *settings.ALLOWED_HOSTS]
    for name in own:
        name = name.lower().rstrip('.')
        if name.startswith('.'):
            if host == name[1:] or host.endswith(name):
                return True
        elif name and host == name:
            return True
    return False


def validate_url(url):
    """Return a Target for `url` or raise Blocked/FetchError. Resolves DNS (once)."""
    if not isinstance(url, str) or not url or len(url) > MAX_URL or any(ord(c) < 33 for c in url.strip()):
        raise Blocked('unusable URL')
    try:
        parts = urlsplit(url.strip())
        port = parts.port
        hostname = parts.hostname
    except ValueError as exc:
        raise Blocked('malformed URL') from exc
    if parts.scheme not in ('http', 'https'):
        raise Blocked('scheme not allowed')
    if '@' in parts.netloc or parts.username is not None or parts.password is not None:
        raise Blocked('credentials in URL')
    if not hostname:
        raise Blocked('no host')
    if port is not None and port not in ALLOWED_PORTS:
        raise Blocked('port not allowed')
    host = hostname
    try:
        ipaddress.ip_address(host)
        is_literal = True
    except ValueError:
        is_literal = False
    if not is_literal:
        if _NUMERIC_HOST.match(host):
            raise Blocked('obfuscated IP address')
        host = host.lower().rstrip('.')
        if (not host or '..' in host or '.' not in host or host.endswith(_LOCAL_SUFFIXES)):
            raise Blocked('local name')
        try:
            host = host.encode('idna').decode('ascii')
        except UnicodeError as exc:
            raise Blocked('invalid host name') from exc
    if _is_own_host(host):
        raise OwnHost('our own site')
    ip = _resolve(host, port or (443 if parts.scheme == 'https' else 80))
    path_query = (parts.path or '/') + (f'?{parts.query}' if parts.query else '')
    clean = f'{parts.scheme}://{host if not is_literal or ":" not in host else f"[{host}]"}'
    clean += f':{port}' if port else ''
    return Target(parts.scheme, host, port, ip, path_query, clean + path_query)


# --- Transport (the only code that touches the network; tests replace _open) -------------------
class _Watchdog:
    """Shuts the socket(s) of one request down at the deadline, whatever phase it is in.

    Socket timeouts restart on every received byte, so they cannot bound a server that drips its
    TLS handshake, headers or body. We keep a duplicate of each socket (TLS wrapping replaces the
    original object) and shut the connection down from a timer thread.
    """

    def __init__(self, deadline):
        self.expired = False
        self._sockets = []
        self._lock = threading.Lock()
        self._timer = threading.Timer(max(0.0, deadline - time.monotonic()), self._expire)
        self._timer.daemon = True

    def __enter__(self):
        self._timer.start()
        return self

    def __exit__(self, *exc):
        self._timer.cancel()
        with self._lock:
            for sock in self._sockets:
                sock.close()
            self._sockets.clear()

    def watch(self, sock):
        with self._lock:
            self._sockets.append(sock.dup())
            if self.expired:
                self._shutdown()

    def check(self):
        if self.expired:
            raise FetchError('deadline exceeded')

    def _expire(self):
        with self._lock:
            self.expired = True
            self._shutdown()

    def _shutdown(self):
        for sock in self._sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:   # already closed by the peer
                pass


def _watched_pool(pool_class, connection_class, watchdog):
    class Connection(connection_class):
        def _new_conn(self):
            sock = super()._new_conn()
            watchdog.watch(sock)
            return sock

    return type(pool_class.__name__, (pool_class,), {'ConnectionCls': Connection})


class _PinnedAdapter(HTTPAdapter):
    """Connects to the pinned IP but verifies the TLS certificate against the real hostname."""

    def __init__(self, host, watchdog=None):
        self._host = host
        self._watchdog = watchdog
        super().__init__(max_retries=0)

    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        pool_kwargs['server_hostname'] = self._host
        pool_kwargs['assert_hostname'] = self._host
        super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)
        if self._watchdog:
            self.poolmanager.pool_classes_by_scheme = {
                'http': _watched_pool(HTTPConnectionPool, HTTPConnection, self._watchdog),
                'https': _watched_pool(HTTPSConnectionPool, HTTPSConnection, self._watchdog),
            }


def _pinned_url(target):
    ip = f'[{target.ip}]' if ':' in target.ip else target.ip
    port = f':{target.port}' if target.port else ''
    return f'{target.scheme}://{ip}{port}{target.path_query}'


@dataclass
class _Response:
    status: int
    headers: dict
    read: object
    close: object


def _open(target, timeout, watchdog=None):
    """Send one GET to the pinned address and return a streaming _Response."""
    session = requests.Session()
    session.trust_env = False           # no proxy, .netrc or CA overrides from the environment
    session.cookies.clear()
    session.mount('https://', _PinnedAdapter(target.host, watchdog))
    session.mount('http://', _PinnedAdapter(target.host, watchdog))
    host_header = target.host + (f':{target.port}' if target.port else '')
    headers = {'Host': host_header, 'User-Agent': USER_AGENT, 'Accept-Encoding': 'identity',
               'Accept': 'text/html,application/xhtml+xml,image/*;q=0.8'}
    try:
        response = session.get(_pinned_url(target), headers=headers, stream=True, allow_redirects=False,
                               timeout=timeout, verify=True)
    except Exception:
        session.close()
        raise

    def close():
        response.close()
        session.close()

    return _Response(response.status_code, {k.lower(): v for k, v in response.headers.items()},
                     lambda n: response.raw.read1(n, decode_content=False), close)   # read1: never waits for n bytes


def _get(url, allowed_types, max_bytes, deadline, stop_at_head=False, truncate=False):
    """GET with manual, validated redirects. Returns (final_url, bytes)."""
    current = url
    for hop in range(MAX_REDIRECTS + 1):
        target = validate_url(current)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise FetchError('deadline exceeded')
        with _Watchdog(deadline) as watchdog:
            try:
                response = _open(target, (min(CONNECT_TIMEOUT, remaining), min(READ_TIMEOUT, remaining)),
                                 watchdog)
            except Exception as exc:   # requests/urllib3/socket/ssl errors: all just "failed"
                watchdog.check()
                raise FetchError(f'request failed: {type(exc).__name__}') from exc
            try:
                watchdog.check()   # a cut connection can look like the end of the headers
                if response.status in (301, 302, 303, 307, 308):
                    location = response.headers.get('location')
                    if not location:
                        raise FetchError('redirect without location')
                    if hop == MAX_REDIRECTS:
                        raise FetchError('too many redirects')
                    current = urljoin(target.url, location.strip())
                    continue
                if response.status in BLOCKED_STATUS:
                    raise Blocked(f'refused with status {response.status}')
                if response.status in (404, 410):
                    raise Gone(f'status {response.status}')
                if response.status != 200:
                    raise FetchError(f'status {response.status}')
                ctype = response.headers.get('content-type', '').split(';')[0].strip().lower()
                if ctype not in allowed_types:
                    raise FetchError('content type not accepted')
                if response.headers.get('content-encoding', 'identity').strip().lower() not in ('', 'identity'):
                    raise FetchError('compressed body refused')
                declared = response.headers.get('content-length', '')
                if not truncate and declared.isdigit() and int(declared) > max_bytes:
                    raise FetchError('body too large')
                try:
                    data = _read_body(response, max_bytes, deadline, stop_at_head, truncate)
                except FetchError:
                    raise
                except Exception as exc:
                    watchdog.check()
                    raise FetchError(f'read failed: {type(exc).__name__}') from exc
                watchdog.check()   # nor may it look like the end of the body
                return target.url, data
            finally:
                try:
                    response.close()
                except Exception:   # closing must never mask the real outcome
                    logger.debug('closing a link-preview response failed', exc_info=True)
    raise FetchError('too many redirects')


def _read_body(response, max_bytes, deadline, stop_at_head, truncate):
    buffer = bytearray()
    while True:
        if time.monotonic() > deadline:
            raise FetchError('deadline exceeded')
        chunk = response.read(CHUNK)
        if not chunk:
            return bytes(buffer)
        buffer += chunk
        if len(buffer) > max_bytes:
            if truncate:
                return bytes(buffer[:max_bytes])
            raise FetchError('body too large')
        if stop_at_head and b'</head' in buffer[-(len(chunk) + 8):].lower():
            return bytes(buffer)


# --- Parsing ------------------------------------------------------------------------------------
class _HeadParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.title = ''
        self._in_title = False
        self._title_done = False
        self.finished = False

    def handle_starttag(self, tag, attrs):
        if self.finished:
            return
        if tag == 'meta':
            attributes = {k.lower(): v for k, v in attrs if v is not None}
            key = (attributes.get('property') or attributes.get('name') or '').strip().lower()
            if key and 'content' in attributes:
                self.meta.setdefault(key, attributes['content'])
        elif tag == 'title' and not self._title_done:
            self._in_title = True
        elif tag == 'body':
            self.finished = True

    def handle_endtag(self, tag):
        if tag == 'title' and self._in_title:
            self._in_title = False
            self._title_done = True
        elif tag == 'head':
            self.finished = True

    def handle_data(self, data):
        if self._in_title and not self.finished and len(self.title) < 2000:
            self.title += data


def clean_text(value, limit):
    """Plain text only: no control or format characters, single spaces, bounded length."""
    text = ''.join(' ' if c in '\r\n\t' else c for c in (value or '')
                   if unicodedata.category(c) not in ('Cc', 'Cf', 'Cs', 'Co', 'Cn') or c in '\r\n\t')
    return ' '.join(text.split())[:limit]


def _decode(body, content_type_header=''):
    charset = 'utf-8'
    match = re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', body[:4096], re.I)
    if match:
        charset = match.group(1).decode('ascii', 'ignore')
    try:
        charset = codecs.lookup(charset).name
    except LookupError:
        charset = 'utf-8'
    return body.decode(charset if charset in _CHARSETS else 'utf-8', errors='replace')


def parse_metadata(body):
    """Return (title, description, site_name, image_ref) from the start of an HTML page."""
    parser = _HeadParser()
    try:
        parser.feed(_decode(body))
        parser.close()
    except Exception:   # html.parser is lenient, but never let hostile markup raise
        logger.debug('link-preview parse error', exc_info=True)
    meta = parser.meta

    def first(*keys):
        return next((meta[k] for k in keys if meta.get(k, '').strip()), '')

    return (clean_text(first('og:title', 'twitter:title') or parser.title, MAX_TITLE),
            clean_text(first('og:description', 'twitter:description', 'description'), MAX_DESCRIPTION),
            clean_text(first('og:site_name'), MAX_SITE_NAME),
            first('og:image', 'og:image:url', 'og:image:secure_url', 'twitter:image', 'twitter:image:src').strip())


# --- Public entry point -------------------------------------------------------------------------
def fetch_preview(url):
    """Fetch public metadata (and the image bytes) for `url`. Never raises."""
    deadline = time.monotonic() + TOTAL_DEADLINE
    result = _video_preview(url, deadline)
    if result is not None:
        return result
    try:
        final_url, body = _get(url, PAGE_TYPES, MAX_HTML, deadline, stop_at_head=True, truncate=True)
        title, description, site_name, image_ref = parse_metadata(body)
        result = PreviewResult('ok', final_url[:MAX_URL], title, description, site_name)
    except FetchError as exc:
        return PreviewResult(exc.status, error=str(exc), gone=getattr(exc, 'gone', False))
    except Exception:
        logger.exception('Unexpected link-preview failure')
        return PreviewResult('failed', error='unexpected error')
    if image_ref:
        _attach_image(result, urljoin(final_url, image_ref), deadline)
    return result


def _attach_image(result, image_url, deadline):
    try:
        _, result.image_data = _get(image_url, IMAGE_TYPES, MAX_IMAGE, deadline)
    except FetchError as exc:
        logger.debug('link-preview image skipped: %s', exc)
    except Exception:
        logger.debug('link-preview image failed', exc_info=True)


def _video_preview(url, deadline):
    """Preview of a YouTube or Vimeo link from the service's oEmbed endpoint, or None.

    Their pages put the metadata beyond the size cap (or behind a consent page).
    """
    player = video.embed_url(url) or ''
    endpoint = next((e for prefix, e in OEMBED if player.startswith(prefix)), None)
    if endpoint is None:
        return None
    try:
        _, body = _get(endpoint + quote(url, safe=''), {'application/json'}, MAX_OEMBED, deadline)
        data = json.loads(body)
        title = clean_text(data['title'], MAX_TITLE)
        author = clean_text(data.get('author_name'), MAX_SITE_NAME)
        result = PreviewResult('ok', url[:MAX_URL], title, f'By {author}' if author else '',
                               clean_text(data.get('provider_name'), MAX_SITE_NAME))
        thumbnail = data.get('thumbnail_url')
    except Exception:
        logger.debug('link-preview oEmbed failed', exc_info=True)
        return None
    if isinstance(thumbnail, str) and thumbnail:
        _attach_image(result, thumbnail, deadline)
    return result
