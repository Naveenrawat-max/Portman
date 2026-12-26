import datetime

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from portman import models as m
from portman.services import moderation

from .helpers import PASSWORD as PW


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'j@example.com', PW)
        self.p = self.user.profile
        m.Profile.objects.filter(pk=self.p.pk).update(visibility='open', email_verified=True)
        self.p.refresh_from_db()
        self.report_url = reverse('report_profile', args=['jane-doe'])


class ReportFormTests(Base):
    def test_anonymous_can_report(self):
        r = self.client.post(self.report_url, {'reason': 'spam', 'details': 'bad'})
        self.assertRedirects(r, reverse('public_profile', args=['jane-doe']), fetch_redirect_response=False)
        rep = m.Report.objects.get()
        self.assertEqual((rep.profile, rep.reason, rep.details), (self.p, 'spam', 'bad'))

    def test_invalid_reason_or_long_details_rejected(self):
        self.client.post(self.report_url, {'reason': 'nope'})
        self.client.post(self.report_url, {'reason': 'other', 'details': 'x' * 301})
        self.assertEqual(m.Report.objects.count(), 0)

    def test_300_chars_ok(self):
        self.client.post(self.report_url, {'reason': 'other', 'details': 'x' * 300})
        self.assertEqual(m.Report.objects.count(), 1)

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(self.report_url).status_code, 405)

    def test_unknown_or_suspended_profile_404(self):
        self.assertEqual(self.client.post(reverse('report_profile', args=['nobody-x']),
                                          {'reason': 'spam'}).status_code, 404)
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.client.post(self.report_url, {'reason': 'spam'}).status_code, 404)

    def test_rate_limited(self):
        codes = [self.client.post(self.report_url, {'reason': 'spam'}).status_code for _ in range(7)]
        self.assertEqual(codes[-1], 429)
        self.assertEqual(m.Report.objects.count(), 5)

    def test_form_on_public_page_not_for_owner(self):
        r = self.client.get(reverse('public_profile', args=['jane-doe']))
        self.assertContains(r, self.report_url)
        self.client.login(username='jane-doe', password=PW)
        r = self.client.get(reverse('public_profile', args=['jane-doe']))
        self.assertNotContains(r, self.report_url)


class ModerationTests(Base):
    def test_hide_profile_locks(self):
        moderation.hide_profile(self.p)
        self.p.refresh_from_db()
        self.assertEqual(self.p.visibility, 'hidden')
        self.assertTrue(self.p.locked_by_admin)

    def test_owner_cannot_reopen_locked(self):
        moderation.hide_profile(self.p)
        self.client.login(username='jane-doe', password=PW)
        r = self.client.post(reverse('set_visibility'), {'visibility': 'open'}, follow=True)
        self.p.refresh_from_db()
        self.assertEqual(self.p.visibility, 'hidden')
        self.assertContains(r, 'reviewed')

    def test_unlock_allows_reopen(self):
        moderation.hide_profile(self.p)
        moderation.unlock_profile(self.p)
        self.client.login(username='jane-doe', password=PW)
        self.client.post(reverse('set_visibility'), {'visibility': 'open'})
        self.p.refresh_from_db()
        self.assertEqual(self.p.visibility, 'open')

    def test_suspend_and_unsuspend(self):
        moderation.suspend_user(self.user)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertEqual(self.client.get(reverse('public_profile', args=['jane-doe'])).status_code, 404)
        moderation.unsuspend_user(self.user)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    def test_unsuspend_ignores_never_verified(self):
        m.Profile.objects.filter(pk=self.p.pk).update(email_verified=False)
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        moderation.unsuspend_user(User.objects.get(pk=self.user.pk))
        self.assertFalse(User.objects.get(pk=self.user.pk).is_active)


class AdminActionTests(Base):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser('boss', 'b@example.com', PW)
        self.client.login(username='boss', password=PW)
        self.report = m.Report.objects.create(profile=self.p, reason='spam')

    def act(self, model, action, obj):
        return self.client.post(reverse(f'admin:portman_{model}_changelist'),
                                {'action': action, '_selected_action': [obj.pk]}, follow=True)

    def test_report_hide_action(self):
        self.act('report', 'hide_reported_profiles', self.report)
        self.p.refresh_from_db()
        self.assertTrue(self.p.locked_by_admin)
        self.assertEqual(self.p.visibility, 'hidden')
        self.report.refresh_from_db()
        self.assertTrue(self.report.resolved)

    def test_report_suspend_action(self):
        self.act('report', 'suspend_reported_accounts', self.report)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_profile_actions(self):
        self.act('profile', 'hide_profiles', self.p)
        self.p.refresh_from_db()
        self.assertTrue(self.p.locked_by_admin)
        self.act('profile', 'unlock_profiles', self.p)
        self.p.refresh_from_db()
        self.assertFalse(self.p.locked_by_admin)

    def test_user_actions(self):
        self.act('profile', 'suspend_accounts', self.p)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.act('profile', 'unsuspend_accounts', self.p)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    def test_non_staff_cannot_use_admin(self):
        self.client.logout()
        self.client.login(username='jane-doe', password=PW)
        r = self.client.post(reverse('admin:portman_report_changelist'),
                             {'action': 'hide_reported_profiles', '_selected_action': [self.report.pk]})
        self.assertEqual(r.status_code, 302)
        self.p.refresh_from_db()
        self.assertFalse(self.p.locked_by_admin)


class StatsTests(Base):
    url = '/admin/portman-stats/'

    def test_requires_staff(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.login(username='jane-doe', password=PW)
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_staff_sees_daily_counts(self):
        User.objects.create_superuser('boss', 'b@example.com', PW)
        now = timezone.now()
        m.Profile.objects.filter(pk=self.p.pk).update(verified_at=now, first_published_at=now)
        self.client.login(username='boss', password=PW)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        rows = r.context['rows']
        self.assertEqual(len(rows), 30)
        today = rows[-1]
        self.assertEqual(today['day'], timezone.localdate())
        self.assertEqual((today['signups'], today['verified'], today['published']), (2, 1, 1))
        self.assertEqual(r.context['totals']['signups'], 2)

    def test_old_data_outside_window_excluded(self):
        User.objects.create_superuser('boss', 'b@example.com', PW)
        User.objects.filter(pk=self.user.pk).update(date_joined=timezone.now() - datetime.timedelta(days=60))
        self.client.login(username='boss', password=PW)
        r = self.client.get(self.url)
        self.assertEqual(r.context['totals']['signups'], 1)
