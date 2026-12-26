"""Session engine, security headers and `check --deploy` hygiene."""
import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from portman import models as m

from .helpers import PASSWORD as PW
from .helpers import NEW_PASSWORD as NEW_PW


class SessionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'jane@example.com', PW)
        m.Profile.objects.filter(user=self.user).update(email_verified=True)

    def test_sessions_are_server_side(self):
        self.assertEqual(settings.SESSION_ENGINE, 'django.contrib.sessions.backends.db')
        self.assertEqual(settings.SESSION_COOKIE_AGE, 14 * 24 * 3600)

    def test_password_change_logs_out_other_devices(self):
        phone, laptop = Client(), Client()
        phone.login(username='jane-doe', password=PW)
        laptop.login(username='jane-doe', password=PW)
        laptop.post(reverse('account_password'),
                    {'old_password': PW, 'new_password1': NEW_PW, 'new_password2': NEW_PW})
        self.assertEqual(laptop.get(reverse('dashboard')).status_code, 200)
        r = phone.get(reverse('dashboard'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/login/', r['Location'])

    def test_deleting_sessions_revokes_access(self):
        c = Client()
        c.login(username='jane-doe', password=PW)
        Session.objects.all().delete()
        self.assertEqual(c.get(reverse('dashboard')).status_code, 302)


class HeaderTests(TestCase):
    def test_security_headers_on_every_response(self):
        r = self.client.get('/')
        self.assertEqual(r['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(r['X-Frame-Options'], 'DENY')
        self.assertEqual(r['Referrer-Policy'], 'same-origin')
        self.assertEqual(r['Cross-Origin-Opener-Policy'], 'same-origin')


class DeployCheckTests(SimpleTestCase):
    """Run the real deploy check in a subprocess with production-like env."""

    def test_check_deploy_only_reports_documented_items(self):
        env = {k: v for k, v in os.environ.items() if k not in ('DEBUG',)}
        env.update(SECRET_KEY='x' * 10 + 'Kq9!zT' * 10, POSTGRES_URL='sqlite:///deploycheck.sqlite3',
                   DEBUG='False', BEHIND_PROXY='True',
                   SITE_URL='https://portman.example.com', EMAIL_HOST='smtp.example.com')
        base = Path(settings.BASE_DIR)
        out = subprocess.run([sys.executable, 'manage.py', 'check', '--deploy'],
                             cwd=base, env=env, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        allowed = {'security.W005', 'security.W021'}   # HSTS subdomains/preload: opt-in, see README
        reported = {tok.strip('()') for line in (out.stdout + out.stderr).splitlines()
                    for tok in line.split() if tok.startswith('(security.')}
        self.assertLessEqual(reported, allowed, out.stdout + out.stderr)


class MediaServingTests(TestCase):
    def test_uploaded_media_is_served_without_debug(self):
        import tempfile
        from django.test import override_settings
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'profiles').mkdir()
            Path(tmp, 'profiles', 'a.txt').write_text('hello')
            with override_settings(MEDIA_ROOT=tmp, DEBUG=False):
                r = self.client.get('/media/profiles/a.txt')
                self.assertEqual(r.status_code, 200)
                self.assertIn(self.client.get('/media/..%2f..%2fmanage.py').status_code, (400, 404))


class ProductionConfigCheckTests(SimpleTestCase):
    def run_check(self, **overrides):
        from django.test import override_settings
        from portman.checks import production_config_check
        with override_settings(**overrides):
            return {e.id for e in production_config_check(None)}

    def test_flags_localhost_site_url_and_missing_email_host(self):
        ids = self.run_check(DEBUG=False, SITE_URL='http://localhost:8000', EMAIL_HOST='',
                             EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend')
        self.assertEqual(ids, {'portman.E001', 'portman.E002'})

    def test_clean_production_config_passes(self):
        self.assertEqual(self.run_check(DEBUG=False, SITE_URL='https://portman.example.com',
                                        EMAIL_HOST='smtp.example.com',
                                        EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend'), set())

    def test_debug_is_exempt(self):
        self.assertEqual(self.run_check(DEBUG=True, SITE_URL='http://localhost:8000', EMAIL_HOST=''), set())
