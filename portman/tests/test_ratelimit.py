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


class WindowExpiryTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_hourly_window_survives_ten_minutes(self):
        from portman.services.ratelimit import hit_user
        with mock.patch('portman.services.ratelimit.time.time', return_value=1000.0):
            self.assertTrue(hit_user(1, 'pdf', 3, 3600))
        with mock.patch('portman.services.ratelimit.time.time', return_value=1600.0):
            self.assertTrue(hit_user(1, 'pdf', 3, 3600))
            self.assertTrue(hit_user(1, 'pdf', 3, 3600))
        # 10+ minutes in, the count is still remembered
        with mock.patch('portman.services.ratelimit.time.time', return_value=1700.0):
            self.assertFalse(hit_user(1, 'pdf', 3, 3600))
        # after the original deadline a new window starts
        with mock.patch('portman.services.ratelimit.time.time', return_value=1000.0 + 3601):
            self.assertTrue(hit_user(1, 'pdf', 3, 3600))

    def test_later_hits_keep_original_deadline_in_database_cache(self):
        import datetime
        from django.core.management import call_command
        from django.db import connection
        from portman.services.ratelimit import hit_user
        caches = {'default': {
            'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
            'LOCATION': 'rl_test_cache'}}
        with override_settings(CACHES=caches):
            call_command('createcachetable', verbosity=0)
            hit_user(7, 'pdf', 30, 3600)
            hit_user(7, 'pdf', 30, 3600)
            with connection.cursor() as c:
                c.execute('SELECT expires FROM rl_test_cache')
                rows = c.fetchall()
            self.assertEqual(len(rows), 1)
            from django.utils import timezone
            exp = rows[0][0]
            if isinstance(exp, str):
                exp = datetime.datetime.fromisoformat(exp)
            if timezone.is_naive(exp):
                exp = timezone.make_aware(exp, datetime.timezone.utc)
            left = (exp - timezone.now()).total_seconds()
            self.assertGreater(left, 3000)   # not reset to the 300 s default


class AdminLoginRateLimitTests(TestCase):
    """/admin/login/ is Django's own view, so it needs its own throttle."""

    def setUp(self):
        cache.clear()
        from django.contrib.auth.models import User
        from .helpers import PASSWORD
        self.url = '/admin/login/'
        self.su = User.objects.create_superuser('boss', 'boss@example.com', PASSWORD)
        self.password = PASSWORD

    def attempt(self, username='boss', password='nope-nope', addr='1.2.3.4'):
        return self.client.post(
            self.url, {'username': username, 'password': password, 'next': '/admin/'},
            REMOTE_ADDR=addr)

    def test_get_is_never_limited(self):
        for _ in range(10):
            self.assertEqual(self.client.get(self.url, REMOTE_ADDR='1.2.3.4').status_code, 200)

    def test_sixth_post_from_one_ip_is_429(self):
        codes = [self.attempt(username=f'user{i}').status_code for i in range(6)]
        self.assertEqual(codes[:5], [200] * 5)
        self.assertEqual(codes[5], 429)
        self.assertEqual(self.attempt(username='other').status_code, 429)

    def test_correct_password_blocked_once_limited(self):
        for i in range(5):
            self.attempt(username=f'user{i}')
        resp = self.attempt(password=self.password)
        self.assertEqual(resp.status_code, 429)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_username_is_limited_across_many_ips(self):
        codes = [self.attempt(addr=f'10.0.0.{i}').status_code for i in range(1, 12)]
        self.assertIn(429, codes)
        self.assertEqual(codes[0], 200)

    def test_username_limit_is_case_insensitive(self):
        codes = [self.attempt(username=name, addr=f'10.1.0.{i}').status_code
                 for i, name in enumerate(['Boss', 'BOSS', 'boss '] * 4)]
        self.assertIn(429, codes)

    def test_normal_login_still_works(self):
        resp = self.attempt(password=self.password)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.client.get('/admin/', REMOTE_ADDR='1.2.3.4').status_code, 200)

    def test_response_has_retry_after(self):
        for i in range(5):
            self.attempt(username=f'user{i}')
        self.assertIn('Retry-After', self.attempt())


class LoginPerNameLimitTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_one_name_from_many_ips_is_limited(self):
        codes = [self.client.post('/login/', {'username': 'victim', 'password': 'x'},
                                  REMOTE_ADDR=f'10.2.0.{i}').status_code for i in range(1, 25)]
        self.assertEqual(codes[0], 200)
        self.assertEqual(codes[-1], 429)

    def test_other_names_are_unaffected(self):
        for i in range(1, 21):
            self.client.post('/login/', {'username': 'victim', 'password': 'x'},
                             REMOTE_ADDR=f'10.3.0.{i}')
        resp = self.client.post('/login/', {'username': 'someone-else', 'password': 'x'},
                                REMOTE_ADDR='10.3.1.1')
        self.assertEqual(resp.status_code, 200)
