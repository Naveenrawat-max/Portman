import importlib

from django.apps import apps as django_apps
from django.contrib import admin
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from portman.models import Profile

from .helpers import PASSWORD as PW, WRONG_PASSWORD


class AdminSearchTests(TestCase):
    def test_every_changelist_with_search_term_loads(self):
        su = User.objects.create_superuser('boss', 'boss@example.com', PW)
        self.client.force_login(su)
        checked = 0
        for model, model_admin in admin.site._registry.items():
            meta = model._meta
            url = reverse(f'admin:{meta.app_label}_{meta.model_name}_changelist')
            resp = self.client.get(url, {'q': 'abc'})
            self.assertEqual(resp.status_code, 200, f'{meta.label} search failed')
            checked += 1
        self.assertGreater(checked, 5)


class MissingProfileTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('legacy', 'legacy@example.com', PW)
        Profile.objects.filter(user=self.user).delete()
        self.user = User.objects.get(pk=self.user.pk)

    def test_dashboard_survives_missing_profile(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(Profile.objects.filter(user=self.user).exists())

    def test_data_migration_creates_profiles_with_unique_usernames(self):
        other = User.objects.create_user('Legacy Two', 'l2@example.com', PW)
        Profile.objects.filter(user=other).delete()
        holder = User.objects.create_user('x1', 'x1@example.com', PW)
        Profile.objects.filter(user=holder).update(username='legacy-two')
        mod = importlib.import_module('portman.migrations.0025_profiles_for_all_users')
        mod.create_missing_profiles(django_apps, None)
        mod.create_missing_profiles(django_apps, None)   # idempotent
        names = list(Profile.objects.filter(user__in=[self.user, other])
                     .values_list('username', flat=True))
        self.assertEqual(len(names), 2)
        self.assertEqual(len(set(names)), 2)
        self.assertIn('legacy', names)
        self.assertIn('legacy-two-2', names)

    def test_login_name_colliding_with_another_users_profile_name(self):
        """D1: 'Bob' has profile 'bob'; profile-less 'bob' must not collide with it."""
        bob_upper = User.objects.create_user('Bob', 'b1@example.com', PW)
        Profile.objects.filter(user=bob_upper).update(username='bob')
        bob_lower = User.objects.create_user('bobby-x', 'b2@example.com', PW)
        Profile.objects.filter(user=bob_lower).delete()
        User.objects.filter(pk=bob_lower.pk).update(username='bob')
        mod = importlib.import_module('portman.migrations.0025_profiles_for_all_users')
        mod.create_missing_profiles(django_apps, None)
        created = Profile.objects.get(user__pk=bob_lower.pk)
        self.assertEqual(created.username, 'bob-2')

    def test_backfilled_profile_of_active_user_counts_as_verified(self):
        mod = importlib.import_module('portman.migrations.0025_profiles_for_all_users')
        mod.create_missing_profiles(django_apps, None)
        self.assertTrue(Profile.objects.get(user=self.user).email_verified)

    def test_backfilled_profile_of_inactive_user_is_not_verified(self):
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        mod = importlib.import_module('portman.migrations.0025_profiles_for_all_users')
        mod.create_missing_profiles(django_apps, None)
        self.assertFalse(Profile.objects.get(user=self.user).email_verified)


from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import Client, override_settings
from django.utils import timezone

from portman.models import ShareLink


class ReportFromShareLinkTests(TestCase):
    def test_reporter_sees_confirmation_on_hidden_card(self):
        cache.clear()
        owner = User.objects.create_user('owner1', 'o@example.com', PW)
        link = ShareLink.objects.create(profile=owner.profile)
        c = Client()
        resp = c.post(reverse('report_profile', args=[owner.profile.username]),
                      {'reason': 'spam'}, follow=True)
        self.assertContains(resp, 'Your report was sent')


class ResendFailureTests(TestCase):
    def test_mail_failure_is_not_a_500(self):
        cache.clear()
        u = User.objects.create_user('pend', 'pend@example.com', PW, is_active=False)
        with mock.patch('portman.services.verification.send_verification_email',
                        side_effect=OSError('smtp down')):
            resp = self.client.post(reverse('verify_resend'), {'email': 'pend@example.com'})
        self.assertEqual(resp.status_code, 200)


class DashboardHeaderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('hdr', 'h@example.com', PW)
        self.client.force_login(self.user)

    def test_hidden_with_active_share_link(self):
        ShareLink.objects.create(profile=self.user.profile)
        resp = self.client.get(reverse('dashboard'))
        self.assertContains(resp, 'share link')
        self.assertNotContains(resp, 'Only you can see your portfolio')

    def test_hidden_without_links(self):
        resp = self.client.get(reverse('dashboard'))
        self.assertContains(resp, 'Only you can see your portfolio')

    def test_expired_link_does_not_count(self):
        ShareLink.objects.create(profile=self.user.profile,
                                 expires_at=timezone.now() - timedelta(days=1))
        resp = self.client.get(reverse('dashboard'))
        self.assertContains(resp, 'Only you can see your portfolio')

    def test_admin_lock_notice(self):
        Profile.objects.filter(pk=self.user.profile.pk).update(locked_by_admin=True)
        resp = self.client.get(reverse('dashboard'))
        self.assertContains(resp, 'hidden after a review')


class ReservedAndCsrfTests(TestCase):
    def test_reserved_usernames(self):
        from django.core.exceptions import ValidationError
        from portman.validators import validate_username
        for name in ('reset', 'password-reset'):
            with self.assertRaises(ValidationError):
                validate_username(name)

    def test_csrf_failure_page_is_styled(self):
        c = Client(enforce_csrf_checks=True)
        resp = c.post(reverse('login'), {'username': 'a', 'password': WRONG_PASSWORD})
        self.assertEqual(resp.status_code, 403)
        self.assertContains(resp, 'Back to home', status_code=403)


class LegalPagesTests(TestCase):
    @override_settings(CONTACT_EMAIL='hello@portman.example')
    def test_pages_have_real_content_and_contact(self):
        for name in ('privacy', 'terms'):
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 200)
            self.assertNotContains(resp, 'Placeholder')
            self.assertContains(resp, 'hello@portman.example')
