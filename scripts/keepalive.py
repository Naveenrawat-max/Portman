#!/usr/bin/env python3
"""Keep a free-plan deployment awake: call /healthz and /tasks/keepalive at the same time.

    SITE_URL=https://your-app.example CRON_TOKEN=... python scripts/keepalive.py

Standard library only. These two URLs are the only ones it ever requests, and it reads at most
1 KB of each answer, so it costs next to no bandwidth. Exit code: 0 ok, 1 a call failed,
2 bad configuration.
"""
import argparse
import os
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

TIMEOUT = 100   # a sleeping free service needs about a minute to start
READ_LIMIT = 1024
LOCAL_HOSTS = ('localhost', '127.0.0.1', '::1')


class NoRedirects(urllib.request.HTTPRedirectHandler):
    # A redirect could carry the Authorization header to another host.
    def redirect_request(self, *args, **kwargs):
        return None


def call(opener, base, path, headers):
    """(succeeded, short description). Never includes headers or error text: they can hold the token."""
    try:
        request = urllib.request.Request(base + path, headers={'User-Agent': 'portman-keepalive', **headers})
        with opener.open(request, timeout=TIMEOUT) as response:
            status, body = response.status, response.read(READ_LIMIT)
    except urllib.error.HTTPError as error:
        error.close()
        return False, f'{path}: HTTP {error.code}'
    except Exception as error:
        return False, f'{path}: failed ({type(error).__name__})'
    if status != 200 or body.strip() != b'ok':
        return False, f'{path}: unexpected answer (HTTP {status})'
    return True, f'{path}: ok'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--url', default=os.environ.get('SITE_URL', ''), help='site address (default: SITE_URL)')
    base = parser.parse_args().url.strip().rstrip('/')
    parts = urlsplit(base)
    local = parts.hostname in LOCAL_HOSTS
    if not parts.hostname or not (parts.scheme == 'https' or (parts.scheme == 'http' and local)):
        print('Set SITE_URL (or --url) to an https:// address. Plain http works only for localhost.')
        return 2

    calls = [('/healthz', {})]
    token = os.environ.get('CRON_TOKEN', '').strip()
    if token:
        calls.append(('/tasks/keepalive', {'Authorization': f'Bearer {token}'}))
    else:
        print('CRON_TOKEN is not set: the database task is skipped.')

    handlers = [NoRedirects()]
    if local:
        handlers.append(urllib.request.ProxyHandler({}))   # never send local calls through a proxy
    opener = urllib.request.build_opener(*handlers)
    with ThreadPoolExecutor(len(calls)) as pool:
        results = list(pool.map(lambda item: call(opener, base, *item), calls))
    for _, line in results:
        print(line)
    return 0 if all(ok for ok, _ in results) else 1


if __name__ == '__main__':
    sys.exit(main())
