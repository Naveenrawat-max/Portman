"""scripts/keepalive.py against a local http server."""
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from django.conf import settings
from django.test import SimpleTestCase

SCRIPT = os.path.join(settings.BASE_DIR, 'scripts', 'keepalive.py')
TOKEN = 'script-test-token-0123456789'


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append((self.path, self.headers.get('Authorization')))
        if self.server.barrier is not None:
            try:
                self.server.barrier.wait(timeout=10)   # passes only if both calls are in flight at once
            except threading.BrokenBarrierError:
                self.server.statuses = {p: 500 for p in ('/healthz', '/tasks/keepalive')}
        status = self.server.statuses.get(self.path, 200)
        self.send_response(status)
        if status == 302:
            self.send_header('Location', '/elsewhere')
        self.end_headers()
        self.wfile.write(self.server.body)

    def log_message(self, *args):
        pass


class KeepaliveScriptTests(SimpleTestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.requests, self.server.statuses, self.server.barrier = [], {}, None
        self.server.body = b'ok'
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f'http://127.0.0.1:{self.server.server_port}'

    def run_script(self, *args, **env):
        base = {k: v for k, v in os.environ.items() if k not in ('SITE_URL', 'CRON_TOKEN')}
        result = subprocess.run([sys.executable, SCRIPT, *args], env={**base, **env},
                                capture_output=True, text=True, timeout=60)
        self.assertNotIn(TOKEN, result.stdout + result.stderr)
        return result

    def test_calls_both_in_parallel_and_sends_the_token_only_to_the_task(self):
        self.server.barrier = threading.Barrier(2)
        result = self.run_script(SITE_URL=self.url + '/', CRON_TOKEN=TOKEN)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(self.server.requests),
                         [('/healthz', None), ('/tasks/keepalive', f'Bearer {TOKEN}')])

    def test_without_a_token_only_healthz_is_called(self):
        result = self.run_script('--url', self.url)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.server.requests, [('/healthz', None)])

    def test_either_failure_exits_non_zero(self):
        for path in ('/healthz', '/tasks/keepalive'):
            self.server.statuses = {path: 503}
            result = self.run_script(SITE_URL=self.url, CRON_TOKEN=TOKEN)
            self.assertEqual(result.returncode, 1, path)
            self.assertIn(f'{path}: HTTP 503', result.stdout)

    def test_redirects_are_not_followed(self):
        self.server.statuses = {'/tasks/keepalive': 302}
        result = self.run_script(SITE_URL=self.url, CRON_TOKEN=TOKEN)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('/elsewhere', [path for path, _ in self.server.requests])

    def test_a_200_that_is_not_ok_fails(self):
        self.server.body = b'<html>some other page</html>' * 1000
        self.assertEqual(self.run_script('--url', self.url).returncode, 1)

    def test_refuses_plain_http_and_a_missing_url(self):
        for args in (['--url', 'http://example.com'], ['--url', 'ftp://localhost'], []):
            started = time.monotonic()
            result = self.run_script(*args, CRON_TOKEN=TOKEN)
            self.assertEqual(result.returncode, 2, args)
            self.assertLess(time.monotonic() - started, 10)

    def test_a_token_with_a_line_break_is_not_echoed(self):
        result = self.run_script('--url', self.url, CRON_TOKEN=f'{TOKEN}\n{TOKEN}')
        self.assertEqual(result.returncode, 1)
