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

    def test_ignores_forwarded_for_by_default(self):
        req = self.rf.post('/', REMOTE_ADDR='10.0.0.1', HTTP_X_FORWARDED_FOR='9.9.9.9')
        self.assertEqual(client_ip(req), '10.0.0.1')
