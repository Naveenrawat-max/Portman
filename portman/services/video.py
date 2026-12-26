"""Demo video links: turn a YouTube, Vimeo or Loom page URL into its player URL.

The result is built from a constant prefix and a strictly matched ID, so nothing else the owner
typed can reach the iframe. Any other URL gives None and is shown as an ordinary link.
"""
import re
from urllib.parse import parse_qs, urlsplit

YOUTUBE_ID = re.compile(r'[A-Za-z0-9_-]{11}')
VIMEO_ID = re.compile(r'[0-9]{1,12}')
VIMEO_HASH = re.compile(r'[0-9a-f]{6,20}')   # access code of an unlisted video
LOOM_ID = re.compile(r'[0-9a-f]{32}')

YOUTUBE_HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com',
                 'youtube-nocookie.com', 'www.youtube-nocookie.com'}
VIMEO_HOSTS = {'vimeo.com', 'www.vimeo.com'}
LOOM_HOSTS = {'loom.com', 'www.loom.com'}


def _match(pattern, value):
    return value if pattern.fullmatch(value) else None


def _youtube(video_id):
    video_id = _match(YOUTUBE_ID, video_id)
    return f'https://www.youtube-nocookie.com/embed/{video_id}' if video_id else None


def _vimeo(video_id, access_hash=''):
    if not VIMEO_ID.fullmatch(video_id):
        return None
    if access_hash and not VIMEO_HASH.fullmatch(access_hash):
        return None
    query = f'h={access_hash}&dnt=1' if access_hash else 'dnt=1'
    return f'https://player.vimeo.com/video/{video_id}?{query}'


def embed_url(url):
    """Player URL for a supported video link, or None."""
    try:
        parts = urlsplit((url or '').strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ('http', 'https') or parts.username is not None or port not in (None, 80, 443):
        return None
    host = parts.hostname or ''
    path = [p for p in parts.path.split('/') if p]
    query = parse_qs(parts.query)

    if host == 'youtu.be' and len(path) == 1:
        return _youtube(path[0])
    if host in YOUTUBE_HOSTS:
        if path == ['watch']:
            return _youtube(query.get('v', [''])[0])
        if len(path) == 2 and path[0] in ('embed', 'shorts', 'live'):
            return _youtube(path[1])
    if host in VIMEO_HOSTS and len(path) in (1, 2):
        return _vimeo(*path)
    if host == 'player.vimeo.com' and len(path) == 2 and path[0] == 'video':
        return _vimeo(path[1], query.get('h', [''])[0])
    if host in LOOM_HOSTS and len(path) == 2 and path[0] in ('share', 'embed'):
        video_id = _match(LOOM_ID, path[1])
        return f'https://www.loom.com/embed/{video_id}' if video_id else None
    return None
