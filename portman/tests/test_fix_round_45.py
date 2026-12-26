import datetime
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from portman import models as m
from portman.services import email_change, moderation, sharing, verification, views_counter as vc

from .helpers import PASSWORD as PW
from .helpers import NEW_PASSWORD as NEW_PW


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'jane@example.com', PW)
        self.p = self.user.profile
        m.Profile.objects.filter(pk=self.p.pk).update(visibility='open', email_verified=True)
        self.p.refresh_from_db()


class LockedProfileTests(Base):
    def test_locked_hidden_even_with_share_key(self):
        link = sharing.create_link(self.p, None)
        moderation.hide_profile(self.p)
        self.p.refresh_from_db()
        r = self.client.get(f'/jane-doe/?k={link.key}')
        self.assertTemplateUsed(r, 'public/hidden.html')

    def test_locked_even_if_visibility_somehow_open(self):
        m.Profile.objects.filter(pk=self.p.pk).update(locked_by_admin=True, visibility='open')
        r = self.client.get('/jane-doe/')
        self.assertTemplateUsed(r, 'public/hidden.html')

    def test_cannot_create_share_link_while_locked(self):
        moderation.hide_profile(self.p)
        self.client.login(username='jane-doe', password=PW)
        self.client.post(reverse('share_create'), {'expiry': '7d'})
        self.assertEqual(self.p.share_links.count(), 0)

    def test_owner_still_sees_own_locked_profile(self):
        moderation.hide_profile(self.p)
        self.client.login(username='jane-doe', password=PW)
        r = self.client.get('/jane-doe/')
        self.assertTemplateUsed(r, 'public/profile.html')


class EmailChangeFixTests(Base):
    def post(self, email='new@example.com'):
        return self.client.post(reverse('account_email'), {'email': email, 'password': PW})

    def test_token_dies_after_password_change(self):
        token = email_change.make_token(self.user, 'new@example.com')
        self.user.set_password(NEW_PW)
        self.user.save()
        self.assertEqual(self.client.get(reverse('confirm_email_change', args=[token])).status_code, 400)
        self.assertEqual(self.client.post(reverse('confirm_email_change', args=[token])).status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'jane@example.com')

    def test_old_address_notified_on_request(self):
        self.client.login(username='jane-doe', password=PW)
        self.post()
        recipients = sorted(sum((msg.to for msg in mail.outbox), []))
        self.assertEqual(recipients, ['jane@example.com', 'new@example.com'])
        notice = [msg for msg in mail.outbox if msg.to == ['jane@example.com']][0]
        self.assertIn('new@example.com', notice.body)

    def test_get_does_not_apply_and_post_does(self):
        token = email_change.make_token(self.user, 'new@example.com')
        url = reverse('confirm_email_change', args=[token])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'method="post"')
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'jane@example.com')
        self.client.post(url)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'new@example.com')

    def test_post_rechecks_uniqueness(self):
        token = email_change.make_token(self.user, 'new@example.com')
        User.objects.create_user('other-guy', 'new@example.com', PW)
        self.assertEqual(self.client.post(reverse('confirm_email_change', args=[token])).status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'jane@example.com')

    def test_smtp_failure_is_not_a_500(self):
        self.client.login(username='jane-doe', password=PW)
        with mock.patch('portman.services.email_change.send_mail', side_effect=OSError('smtp down')):
            r = self.post()
        self.assertEqual(r.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'jane@example.com')


class UsernameIntegrityTests(Base):
    def test_integrity_error_gives_form_error(self):
        self.client.login(username='jane-doe', password=PW)
        with mock.patch('portman.views_settings.username_change.change_username',
                        side_effect=IntegrityError('dup')):
            r = self.client.post(reverse('account_username'), {'username': 'jane-new', 'password': PW})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'taken')


class OpportunisticPurgeTests(Base):
    def test_old_hashes_purged_when_counting(self):
        old = m.ProfileView.objects.create(profile=self.p, day=timezone.localdate(), visitor_hash='a' * 64)
        m.ProfileView.objects.filter(pk=old.pk).update(created_at=timezone.now() - datetime.timedelta(hours=30))
        r = RequestFactory().get('/x/', HTTP_USER_AGENT='Mozilla/5.0 Firefox/130', REMOTE_ADDR='9.9.9.9')
        self.assertTrue(vc.record_view(self.p, r))
        self.assertFalse(m.ProfileView.objects.filter(pk=old.pk).exists())

    def test_purge_runs_at_most_once_per_hour(self):
        r = RequestFactory().get('/x/', HTTP_USER_AGENT='Mozilla/5.0 Firefox/130', REMOTE_ADDR='9.9.9.9')
        vc.record_view(self.p, r)
        old = m.ProfileView.objects.create(profile=self.p, day=timezone.localdate(), visitor_hash='b' * 64)
        m.ProfileView.objects.filter(pk=old.pk).update(created_at=timezone.now() - datetime.timedelta(hours=30))
        r2 = RequestFactory().get('/x/', HTTP_USER_AGENT='Mozilla/5.0 Firefox/130', REMOTE_ADDR='8.8.8.8')
        vc.record_view(self.p, r2)
        self.assertTrue(m.ProfileView.objects.filter(pk=old.pk).exists())


class BotUaTests(TestCase):
    def test_in_app_browsers_are_humans(self):
        for ua in ['Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605 Mobile/15E148 [LinkedInApp]/9.0',
                   'Mozilla/5.0 (iPhone) Mobile/15E148 Twitter for iPhone/10.0',
                   'Mozilla/5.0 (Linux; Android 14) Chrome/120 Mobile Safari/537 Pinterest for Android/12']:
            self.assertFalse(vc.is_bot(ua), ua)

    def test_crawlers_are_bots(self):
        for ua in ['LinkedInBot/1.0 (compatible; Mozilla/5.0)', 'Twitterbot/1.0', 'facebookexternalhit/1.1',
                   'Slackbot-LinkExpanding 1.0', 'Googlebot/2.1', 'Mozilla/5.0 (compatible; bingbot/2.0)',
                   'Pinterestbot/1.0', 'WhatsApp/2.23', 'TelegramBot (like TwitterBot)', 'Discordbot/2.0']:
            self.assertTrue(vc.is_bot(ua), ua)


class SuspendUnverifiedTests(TestCase):
    def test_verification_link_does_not_undo_suspension(self):
        user = User.objects.create_user('new-guy', 'n@example.com', PW, is_active=False)
        token = verification.make_token(user)
        moderation.suspend_user(user)
        self.client.get(reverse('verify_email', args=[token]))
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertTrue(user.profile.email_verified)

    def test_unsuspend_after_verification_reactivates(self):
        user = User.objects.create_user('new-guy', 'n@example.com', PW, is_active=False)
        moderation.suspend_user(user)
        verification.mark_verified(user)
        user.refresh_from_db()
        self.assertTrue(moderation.unsuspend_user(user))
        user.refresh_from_db()
        self.assertTrue(user.is_active)

    def test_unverified_unsuspended_can_still_verify(self):
        user = User.objects.create_user('new-guy', 'n@example.com', PW, is_active=False)
        moderation.suspend_user(user)
        moderation.unsuspend_user(user)
        verification.mark_verified(user)
        user.refresh_from_db()
        self.assertTrue(user.is_active)


class RedirectHeaderTests(Base):
    def test_301_has_max_age_and_no_referrer_with_key(self):
        self.client.login(username='jane-doe', password=PW)
        self.client.post(reverse('account_username'), {'username': 'jane-new', 'password': PW})
        self.client.logout()
        r = self.client.get('/jane-doe/?k=abc')
        self.assertEqual(r.status_code, 301)
        self.assertIn('max-age=', r['Cache-Control'])
        self.assertEqual(r['Referrer-Policy'], 'no-referrer')
        r = self.client.get('/Jane-Doe/')
        self.assertIn('max-age=', r['Cache-Control'])


class AdminPermissionTests(Base):
    def test_actions_need_change_permission(self):
        from django.contrib import admin
        ma = admin.site._registry[m.Profile]
        req = RequestFactory().get('/')
        viewer = User.objects.create_user('viewer', 'v@example.com', PW, is_staff=True)
        from django.contrib.auth.models import Permission
        viewer.user_permissions.add(Permission.objects.get(codename='view_profile'))
        viewer = User.objects.get(pk=viewer.pk)
        req.user = viewer
        self.assertEqual(ma.get_actions(req), {})
        viewer.user_permissions.add(Permission.objects.get(codename='change_profile'))
        req.user = User.objects.get(pk=viewer.pk)
        self.assertIn('hide_profiles', ma.get_actions(req))
        rep = admin.site._registry[m.Report]
        req.user = User.objects.get(pk=viewer.pk)
        self.assertNotIn('suspend_reported_accounts', rep.get_actions(req))
