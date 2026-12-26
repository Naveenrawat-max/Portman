from unittest import mock

from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings

from portman.services.ratelimit import client_ip, hit


class RateLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.rf = RequestFactory()

    def test_allows_five_then_blocks(self):
        req = self.rf.post('/', REMOTE_ADDR='1.2.3.4')
        self.assertEqual([hit(req, 'k') for _ in range(6)], [True] * 5 + [False])

    def test_scoped_by_ip_and_key(self):
        for _ in range(5):
            hit(self.rf.post('/', REMOTE_ADDR='1.2.3.4'), 'k')
        self.assertTrue(hit(self.rf.post('/', REMOTE_ADDR='5.6.7.8'), 'k'))
        self.assertTrue(hit(self.rf.post('/', REMOTE_ADDR='1.2.3.4'), 'other'))

    @override_settings(TRUSTED_PROXY_COUNT=1)
    def test_uses_forwarded_for_behind_proxy(self):
        req = self.rf.post('/', REMOTE_ADDR='10.0.0.1', HTTP_X_FORWARDED_FOR='9.9.9.9, 8.8.8.8')
        self.assertEqual(client_ip(req), '8.8.8.8')

    @override_settings(TRUSTED_PROXY_COUNT=0)
    def test_ignores_forwarded_for_when_no_proxy(self):
        req = self.rf.post('/', REMOTE_ADDR='10.0.0.1', HTTP_X_FORWARDED_FOR='9.9.9.9')
        self.assertEqual(client_ip(req), '10.0.0.1')

    def test_empty_ip_uses_shared_bucket_with_higher_limit(self):
        req = self.rf.post('/', REMOTE_ADDR='')
        results = [hit(req, 'k') for _ in range(30)]
        self.assertTrue(all(results[:20]))
        self.assertFalse(results[-1])

    def test_invalid_ip_not_blocked_outright(self):
        self.assertTrue(hit(self.rf.post('/', REMOTE_ADDR='garbage'), 'k'))

    def test_incr_race_does_not_crash(self):
        req = self.rf.post('/', REMOTE_ADDR='1.2.3.4')
        hit(req, 'k')
        with mock.patch.object(cache, 'incr', side_effect=ValueError):
            self.assertTrue(hit(req, 'k'))

    def test_trusted_proxy_count_defaults_to_one_behind_proxy(self):
        import subprocess, sys, os
        env = dict(os.environ, BEHIND_PROXY='true', SECRET_KEY='x', POSTGRES_URL='sqlite:///x.sqlite3')
        env.pop('TRUSTED_PROXY_COUNT', None)
        out = subprocess.run([sys.executable, '-c',
            'import django,os;os.environ["DJANGO_SETTINGS_MODULE"]="Portfolio.settings";'
            'from django.conf import settings;print(settings.TRUSTED_PROXY_COUNT)'],
            env=env, capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        self.assertEqual(out.stdout.strip().splitlines()[-1], '1', out.stderr)
