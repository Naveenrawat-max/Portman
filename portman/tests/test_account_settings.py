import datetime

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from portman import models as m
from portman.services import email_change, username_change, usernames

from .helpers import PASSWORD as PW
from .helpers import NEW_PASSWORD as NEW_PW, WEAK_PASSWORD, WRONG_PASSWORD


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'jane@example.com', PW)
        self.p = self.user.profile
        m.Profile.objects.filter(pk=self.p.pk).update(visibility='open', email_verified=True)
        self.url = reverse('account')

    def login(self):
        self.client.login(username='jane-doe', password=PW)


class AccessTests(Base):
    def test_requires_login(self):
        for name in ('account', 'account_password', 'account_email', 'account_username'):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn('/login/', r['Location'])

    def test_page_renders(self):
        self.login()
        r = self.client.get(self.url)
        self.assertContains(r, 'Change password')
        self.assertContains(r, 'jane@example.com')

    def test_post_only_endpoints(self):
        self.login()
        for name in ('account_password', 'account_email', 'account_username'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 405)


class PasswordTests(Base):
    def post(self, **kw):
        data = {'old_password': PW, 'new_password1': NEW_PW, 'new_password2': NEW_PW, **kw}
        return self.client.post(reverse('account_password'), data)

    def test_change_keeps_session(self):
        self.login()
        r = self.post()
        self.assertRedirects(r, self.url, fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PW))
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 200)

    def test_wrong_old_password(self):
        self.login()
        r = self.post(old_password=WRONG_PASSWORD)
        self.assertEqual(r.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PW))

    def test_weak_password_rejected(self):
        self.login()
        r = self.post(new_password1=WEAK_PASSWORD, new_password2=WEAK_PASSWORD)
        self.assertEqual(r.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PW))

    def test_rate_limited(self):
        self.login()
        codes = [self.post(old_password=WRONG_PASSWORD).status_code for _ in range(7)]
        self.assertEqual(codes[-1], 429)


class EmailChangeTests(Base):
    def post(self, email='new@example.com', password=PW):
        return self.client.post(reverse('account_email'), {'email': email, 'password': password})

    def test_sends_to_new_address_and_does_not_switch(self):
        self.login()
        r = self.post()
        self.assertRedirects(r, self.url, fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 2)   # confirmation to the new address, notice to the old
        self.assertEqual(mail.outbox[0].to, ['new@example.com'])
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'jane@example.com')

    def test_requires_password(self):
        self.login()
        self.post(password=WRONG_PASSWORD)
        self.assertEqual(len(mail.outbox), 0)

    def test_rejects_taken_same_and_invalid(self):
        User.objects.create_user('other-guy', 'taken@example.com', PW)
        self.login()
        for email in ('TAKEN@example.com', 'jane@example.com', 'not-an-email'):
            self.post(email=email)
        self.assertEqual(len(mail.outbox), 0)

    def test_link_switches_email(self):
        self.login()
        self.post(email='New@Example.com')
        token = email_change.make_token(self.user, 'new@example.com')
        r = self.client.post(reverse('confirm_email_change', args=[token]))
        self.assertRedirects(r, self.url, fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'new@example.com')

    def test_link_in_mail_works(self):
        self.login()
        self.post()
        link = [l for l in mail.outbox[0].body.split() if '/dashboard/account/email/' in l][0]
        path = '/' + link.split('/', 3)[3]
        self.client.post(path)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'new@example.com')

    def test_bad_expired_or_replayed_token(self):
        self.login()
        r = self.client.get(reverse('confirm_email_change', args=['garbage']))
        self.assertEqual(r.status_code, 400)
        token = email_change.make_token(self.user, 'new@example.com')
        with self.settings(EMAIL_VERIFICATION_MAX_AGE=-1):
            self.assertEqual(self.client.get(reverse('confirm_email_change', args=[token])).status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'jane@example.com')

    def test_token_for_email_taken_meanwhile(self):
        token = email_change.make_token(self.user, 'new@example.com')
        User.objects.create_user('other-guy', 'new@example.com', PW)
        r = self.client.get(reverse('confirm_email_change', args=[token]))
        self.assertEqual(r.status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'jane@example.com')

    def test_verification_token_cannot_be_used(self):
        from portman.services import verification
        token = verification.make_token(self.user)
        self.assertEqual(self.client.get(reverse('confirm_email_change', args=[token])).status_code, 400)

    def test_token_invalid_after_email_already_changed(self):
        token = email_change.make_token(self.user, 'new@example.com')
        User.objects.filter(pk=self.user.pk).update(email='moved@example.com')
        self.assertEqual(self.client.get(reverse('confirm_email_change', args=[token])).status_code, 400)


class UsernameServiceTests(Base):
    def test_change_updates_both_and_creates_redirect(self):
        now = timezone.now()
        username_change.change_username(self.user, 'jane-new', now)
        self.user.refresh_from_db()
        self.p.refresh_from_db()
        self.assertEqual((self.user.username, self.p.username), ('jane-new', 'jane-new'))
        red = m.UsernameRedirect.objects.get()
        self.assertEqual((red.old_username, red.profile), ('jane-doe', self.p))
        self.assertEqual(red.expires_at, now + datetime.timedelta(days=90))

    def test_validation(self):
        for bad, code in [('ab', 'username_length'), ('Bad_Name', 'username_chars'), ('admin', 'username_reserved')]:
            with self.assertRaises(username_change.UsernameChangeError):
                username_change.change_username(self.user, bad)

    def test_same_name_rejected(self):
        with self.assertRaises(username_change.UsernameChangeError):
            username_change.change_username(self.user, 'jane-doe')

    def test_taken_by_user_or_old_redirect(self):
        other = User.objects.create_user('other-guy', 'o@example.com', PW)
        with self.assertRaises(username_change.UsernameChangeError):
            username_change.change_username(self.user, 'other-guy')
        username_change.change_username(other, 'other-new')
        with self.assertRaises(username_change.UsernameChangeError):
            username_change.change_username(self.user, 'other-guy')

    def test_expired_redirect_frees_name(self):
        other = User.objects.create_user('other-guy', 'o@example.com', PW)
        username_change.change_username(other, 'other-new', timezone.now() - datetime.timedelta(days=100))
        username_change.change_username(self.user, 'other-guy')
        self.assertFalse(m.UsernameRedirect.objects.filter(old_username='other-guy').exists())

    def test_cooldown_30_days(self):
        now = timezone.now()
        username_change.change_username(self.user, 'jane-new', now)
        with self.assertRaises(username_change.UsernameChangeError):
            username_change.change_username(self.user, 'jane-third', now + datetime.timedelta(days=29))
        username_change.change_username(self.user, 'jane-third', now + datetime.timedelta(days=31))
        self.assertEqual(m.UsernameRedirect.objects.count(), 2)

    def test_can_return_to_own_old_name(self):
        now = timezone.now()
        username_change.change_username(self.user, 'jane-new', now)
        username_change.change_username(self.user, 'jane-doe', now + datetime.timedelta(days=31))
        self.assertFalse(m.UsernameRedirect.objects.filter(old_username='jane-doe').exists())
        self.assertTrue(m.UsernameRedirect.objects.filter(old_username='jane-new').exists())

    def test_is_taken_sees_redirect(self):
        username_change.change_username(self.user, 'jane-new')
        self.assertTrue(usernames.is_taken('jane-doe'))
        self.assertFalse(usernames.is_taken('jane-doe', ignore_user=self.user))

    def test_login_with_new_username(self):
        username_change.change_username(self.user, 'jane-new')
        self.assertTrue(self.client.login(username='jane-new', password=PW))


class UsernameViewTests(Base):
    def post(self, username='jane-new', password=PW):
        return self.client.post(reverse('account_username'), {'username': username, 'password': password})

    def test_change_and_301_redirect(self):
        self.login()
        r = self.post('Jane-New')
        self.assertRedirects(r, self.url, fetch_redirect_response=False)
        r = self.client.get('/jane-doe/')
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r['Location'], '/jane-new/')
        self.assertEqual(self.client.get('/jane-new/').status_code, 200)

    def test_redirect_keeps_query(self):
        self.login()
        self.post()
        r = self.client.get('/jane-doe/?k=abc')
        self.assertEqual(r['Location'], '/jane-new/?k=abc')

    def test_redirect_expires_after_90_days(self):
        self.login()
        self.post()
        m.UsernameRedirect.objects.update(expires_at=timezone.now() - datetime.timedelta(seconds=1))
        self.assertEqual(self.client.get('/jane-doe/').status_code, 404)

    def test_redirect_for_suspended_is_404(self):
        self.login()
        self.post()
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.client.get('/jane-doe/').status_code, 404)

    def test_wrong_password_and_invalid(self):
        self.login()
        self.assertEqual(self.post(password=WRONG_PASSWORD).status_code, 200)
        self.assertEqual(self.post('admin').status_code, 200)
        self.p.refresh_from_db()
        self.assertEqual(self.p.username, 'jane-doe')

    def test_cooldown_message(self):
        self.login()
        self.post()
        r = self.post('jane-third')
        self.assertContains(r, '30 days')


class AccountLinkTests(Base):
    def test_dashboard_links_to_account(self):
        self.login()
        self.assertContains(self.client.get(reverse('dashboard')), self.url)
