import os
import re
import tempfile
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail, signing
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from portman.models import Profile
from portman.services.verification import make_token

from .helpers import NEW_PASSWORD, PASSWORD, WEAK_PASSWORD, WRONG_PASSWORD


def signup_data(**over):
    data = {
        'name': 'Jane Doe', 'username': 'jane-doe', 'email': 'Jane@Example.com',
        'password1': PASSWORD, 'password2': PASSWORD, 'accept_terms': 'on',
    }
    data.update(over)
    return data


class AuthTestCase(TestCase):
    def setUp(self):
        cache.clear()

    def make_user(self, username='jane-doe', email='jane@example.com', active=True, verified=True):
        user = User.objects.create_user(username, email, PASSWORD, is_active=active)
        Profile.objects.filter(user=user).update(email_verified=verified)
        return user


class SignupTests(AuthTestCase):
    def test_get_form(self):
        self.assertEqual(self.client.get(reverse('register')).status_code, 200)

    def test_signup_creates_inactive_user_and_sends_email(self):
        resp = self.client.post(reverse('register'), signup_data())
        self.assertRedirects(resp, reverse('verify_sent'))
        user = User.objects.get(username='jane-doe')
        self.assertFalse(user.is_active)
        self.assertEqual(user.email, 'jane@example.com')
        self.assertEqual((user.first_name, user.last_name), ('Jane', 'Doe'))
        profile = user.profile
        self.assertEqual(profile.username, 'jane-doe')
        self.assertFalse(profile.email_verified)
        self.assertIsNotNone(profile.consent_at)
        self.assertEqual(profile.visibility, 'hidden')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['jane@example.com'])
        self.assertIn('/verify/', mail.outbox[0].body)

    def test_email_send_failure_does_not_500(self):
        with mock.patch('portman.views_accounts.verification.send_verification_email',
                        side_effect=OSError('smtp down')):
            resp = self.client.post(reverse('register'), signup_data(), follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(User.objects.filter(username='jane-doe').exists())
        self.assertContains(resp, 'send the verification email')

    def test_integrity_race_shows_form_error(self):
        from django.db import IntegrityError
        with mock.patch('portman.views_accounts.accounts.create_inactive_account',
                        side_effect=IntegrityError):
            resp = self.client.post(reverse('register'), signup_data())
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'already')

    def test_username_is_lowercased(self):
        self.client.post(reverse('register'), signup_data(username='Jane-Doe'))
        self.assertTrue(Profile.objects.filter(username='jane-doe').exists())

    def test_requires_terms(self):
        data = signup_data()
        del data['accept_terms']
        resp = self.client.post(reverse('register'), data)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_rejects_reserved_and_invalid_username(self):
        for bad in ['admin', 'ab', 'bad_name', 'x' * 31]:
            self.client.post(reverse('register'), signup_data(username=bad))
        self.assertFalse(User.objects.exists())

    def test_rejects_duplicate_email_case_insensitive(self):
        self.make_user()
        resp = self.client.post(reverse('register'), signup_data(username='other', email='JANE@example.com'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(User.objects.count(), 1)

    def test_rejects_duplicate_username(self):
        self.make_user()
        self.client.post(reverse('register'), signup_data(email='x@example.com'))
        self.assertEqual(User.objects.count(), 1)

    def test_password_validators_apply(self):
        resp = self.client.post(reverse('register'), signup_data(password1=WEAK_PASSWORD, password2=WEAK_PASSWORD))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_password_mismatch(self):
        self.client.post(reverse('register'), signup_data(password2=NEW_PASSWORD))
        self.assertFalse(User.objects.exists())

    def test_rate_limited(self):
        for i in range(5):
            self.client.post(reverse('register'), signup_data(username=f'user-{i}', email=f'u{i}@example.com'))
        resp = self.client.post(reverse('register'), signup_data(username='user-9', email='u9@example.com'))
        self.assertEqual(resp.status_code, 429)
        self.assertFalse(User.objects.filter(username='user-9').exists())


class VerifyTests(AuthTestCase):
    def test_valid_link_activates(self):
        user = self.make_user(active=False, verified=False)
        resp = self.client.get(reverse('verify_email', args=[make_token(user)]))
        self.assertRedirects(resp, reverse('login'))
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(user.profile.email_verified)

    def test_link_works_twice_without_harm(self):
        user = self.make_user(active=False, verified=False)
        token = make_token(user)
        self.client.get(reverse('verify_email', args=[token]))
        self.assertEqual(self.client.get(reverse('verify_email', args=[token])).status_code, 302)

    def test_expired_link(self):
        user = self.make_user(active=False, verified=False)
        token = make_token(user)
        future = timezone.now() + timedelta(hours=25)
        with mock.patch('time.time', return_value=future.timestamp()):
            resp = self.client.get(reverse('verify_email', args=[token]))
        self.assertEqual(resp.status_code, 400)
        self.assertContains(resp, 'expired', status_code=400)
        user.refresh_from_db()
        self.assertFalse(user.is_active)

    def test_tampered_link(self):
        user = self.make_user(active=False, verified=False)
        resp = self.client.get(reverse('verify_email', args=[make_token(user) + 'x']))
        self.assertEqual(resp.status_code, 400)
        user.refresh_from_db()
        self.assertFalse(user.is_active)

    def test_token_for_other_purpose_rejected(self):
        user = self.make_user(active=False, verified=False)
        token = signing.dumps({'uid': user.pk, 'email': user.email}, salt='something-else')
        self.assertEqual(self.client.get(reverse('verify_email', args=[token])).status_code, 400)

    def test_token_invalid_after_email_changed(self):
        user = self.make_user(active=False, verified=False)
        token = make_token(user)
        user.email = 'new@example.com'
        user.save()
        self.assertEqual(self.client.get(reverse('verify_email', args=[token])).status_code, 400)

    def test_resend_sends_for_unverified(self):
        self.make_user(active=False, verified=False)
        resp = self.client.post(reverse('verify_resend'), {'email': 'JANE@example.com'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)

    def test_resend_does_not_reveal_unknown_or_verified(self):
        self.make_user()
        for email in ['nobody@example.com', 'jane@example.com']:
            resp = self.client.post(reverse('verify_resend'), {'email': email})
            self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_resend_unknown_address_sends_no_mail(self):
        resp = self.client.post(reverse('verify_resend'), {'email': 'ghost@example.com'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(mail.outbox, [])

    def test_token_valid_at_23h(self):
        user = self.make_user(active=False, verified=False)
        token = make_token(user)
        later = timezone.now() + timedelta(hours=23)
        with mock.patch('time.time', return_value=later.timestamp()):
            resp = self.client.get(reverse('verify_email', args=[token]))
        self.assertRedirects(resp, reverse('login'))
        user.refresh_from_db()
        self.assertTrue(user.is_active)

    def test_resend_rate_limited(self):
        for _ in range(5):
            self.client.post(reverse('verify_resend'), {'email': 'a@example.com'})
        resp = self.client.post(reverse('verify_resend'), {'email': 'a@example.com'})
        self.assertEqual(resp.status_code, 429)

    def test_resend_get(self):
        self.assertEqual(self.client.get(reverse('verify_resend')).status_code, 200)


class LoginTests(AuthTestCase):
    def test_login_by_username(self):
        self.make_user()
        resp = self.client.post(reverse('login'), {'username': 'jane-doe', 'password': PASSWORD})
        self.assertRedirects(resp, reverse('dashboard'), fetch_redirect_response=False)
        self.assertIn('_auth_user_id', self.client.session)

    def test_login_by_email_any_case(self):
        self.make_user()
        resp = self.client.post(reverse('login'), {'username': 'Jane@Example.com', 'password': PASSWORD})
        self.assertEqual(resp.status_code, 302)

    def test_unverified_blocked_with_clear_message(self):
        self.make_user(active=False, verified=False)
        resp = self.client.post(reverse('login'), {'username': 'jane-doe', 'password': PASSWORD})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'verify your email')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_wrong_password_on_unverified_does_not_leak(self):
        self.make_user(active=False, verified=False)
        resp = self.client.post(reverse('login'), {'username': 'jane-doe', 'password': WRONG_PASSWORD})
        self.assertNotContains(resp, 'verify your email')

    def test_suspended_verified_account_not_told_to_verify(self):
        self.make_user(active=False, verified=True)
        resp = self.client.post(reverse('login'), {'username': 'jane-doe', 'password': PASSWORD})
        self.assertNotContains(resp, 'verify your email')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_bad_credentials(self):
        self.make_user()
        resp = self.client.post(reverse('login'), {'username': 'jane-doe', 'password': WRONG_PASSWORD})
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_rate_limited(self):
        self.make_user()
        for _ in range(5):
            self.client.post(reverse('login'), {'username': 'jane-doe', 'password': WRONG_PASSWORD})
        resp = self.client.post(reverse('login'), {'username': 'jane-doe', 'password': PASSWORD})
        self.assertEqual(resp.status_code, 429)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_external_next_not_followed(self):
        self.make_user()
        for target in ['https://evil.example/', '//evil.example/']:
            resp = self.client.post(reverse('login') + '?next=' + target,
                                    {'username': 'jane-doe', 'password': PASSWORD})
            self.assertEqual(resp.status_code, 302)
            self.assertNotIn('evil.example', resp.url)
            self.client.logout()
            cache.clear()

    def test_database_refuses_duplicate_emails_ignoring_case(self):
        from django.db import IntegrityError, transaction
        self.make_user('first', 'dup@example.com')
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user('second', 'DUP@Example.com', PASSWORD)

    def test_many_users_may_have_no_email(self):
        User.objects.create_user('no-mail-1', '', PASSWORD)
        User.objects.create_user('no-mail-2', '', PASSWORD)

    def test_signup_race_on_email_gives_form_error_not_500(self):
        self.make_user('first', 'jane@example.com')
        with mock.patch('portman.forms.email_in_use', return_value=False):
            resp = self.client.post(reverse('register'), signup_data(username='second'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'already registered')
        self.assertFalse(User.objects.filter(username='second').exists())

    def test_email_change_race_on_email_is_taken_not_500(self):
        from portman.services import email_change
        from portman.services.verification import VerificationError
        owner = self.make_user('owner', 'owner@example.com')
        mover = self.make_user('mover', 'mover@example.com')
        token = email_change.make_token(mover, 'owner@example.com')
        with mock.patch.object(email_change, 'read_token', return_value=(mover, 'owner@example.com')):
            with self.assertRaises(VerificationError) as ctx:
                email_change.apply_change(token)
        self.assertEqual(ctx.exception.code, 'taken')
        mover.refresh_from_db()
        self.assertEqual(mover.email, 'mover@example.com')
        self.assertEqual(owner.email, 'owner@example.com')

    def test_logout_requires_post(self):
        user = self.make_user()
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        self.assertIn('_auth_user_id', self.client.session)
        resp = self.client.post(reverse('logout'))
        self.assertEqual(resp.status_code, 302)
        self.assertNotIn('_auth_user_id', self.client.session)


class PasswordResetTests(AuthTestCase):
    def test_reset_flow(self):
        user = self.make_user()
        resp = self.client.post(reverse('forget_password'), {'email': 'jane@example.com'})
        self.assertRedirects(resp, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r'http\S+/reset/\S+', mail.outbox[0].body).group(0)
        resp = self.client.get(link, follow=True)
        self.assertEqual(resp.status_code, 200)
        post_url = resp.redirect_chain[-1][0]
        new = NEW_PASSWORD
        resp = self.client.post(post_url, {'new_password1': new, 'new_password2': new})
        self.assertRedirects(resp, reverse('password_reset_complete'))
        user.refresh_from_db()
        self.assertTrue(user.check_password(new))

    def test_unknown_email_no_mail_same_redirect(self):
        resp = self.client.post(reverse('forget_password'), {'email': 'nobody@example.com'})
        self.assertRedirects(resp, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 0)

    def test_pages_render(self):
        self.assertEqual(self.client.get(reverse('forget_password')).status_code, 200)
        self.assertEqual(self.client.get(reverse('password_reset_done')).status_code, 200)
        self.assertEqual(self.client.get(reverse('password_reset_complete')).status_code, 200)

    def test_rate_limited(self):
        for _ in range(5):
            self.client.post(reverse('forget_password'), {'email': 'a@example.com'})
        resp = self.client.post(reverse('forget_password'), {'email': 'a@example.com'})
        self.assertEqual(resp.status_code, 429)


class DeleteAccountTests(AuthTestCase):
    def setUp(self):
        super().setUp()
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        self.override = override_settings(MEDIA_ROOT=self.media.name)
        self.override.enable()
        self.addCleanup(self.override.disable)

    def test_requires_login(self):
        resp = self.client.get(reverse('delete_account'))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse('login'), resp.url)
        self.assertEqual(self.client.post(reverse('delete_account'), {'password': PASSWORD}).status_code, 302)

    def test_confirmation_page(self):
        self.client.force_login(self.make_user())
        self.assertEqual(self.client.get(reverse('delete_account')).status_code, 200)

    def test_wrong_password_keeps_account(self):
        user = self.make_user()
        self.client.force_login(user)
        resp = self.client.post(reverse('delete_account'), {'password': WRONG_PASSWORD})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(User.objects.filter(pk=user.pk).exists())

    def test_deletes_user_entries_and_files(self):
        from portman.models import Project, Skill
        user = self.make_user()
        profile = user.profile
        profile.profile_picture.save('me.png', SimpleUploadedFile('me.png', b'img'), save=True)
        path = profile.profile_picture.path
        self.assertTrue(os.path.exists(path))
        Skill.objects.create(profile=profile, name='Py', level='Expert')
        Project.objects.create(profile=profile, title='P', description='d', tools_used='x', start_date='2024-01-01')
        self.client.force_login(user)
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(reverse('delete_account'), {'password': PASSWORD})
        self.assertRedirects(resp, reverse('home'), fetch_redirect_response=False)
        self.assertFalse(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(Profile.objects.exists())
        self.assertFalse(Skill.objects.exists())
        self.assertFalse(Project.objects.exists())
        self.assertFalse(os.path.exists(path))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_delete_attempts_rate_limited(self):
        self.client.force_login(self.make_user())
        for _ in range(5):
            self.client.post(reverse('delete_account'), {'password': WRONG_PASSWORD})
        resp = self.client.post(reverse('delete_account'), {'password': PASSWORD})
        self.assertEqual(resp.status_code, 429)
        self.assertTrue(User.objects.filter(username='jane-doe').exists())

    def test_files_survive_until_commit(self):
        user = self.make_user()
        user.profile.profile_picture.save('me.png', SimpleUploadedFile('me.png', b'img'), save=True)
        path = user.profile.profile_picture.path
        from portman.services.accounts import delete_account
        from portman.models import Project, ProjectImage
        project = Project.objects.create(profile=user.profile, title='t', description='d',
                                         tools_used='x', start_date=timezone.localdate())
        image = ProjectImage.objects.create(
            project=project, image=SimpleUploadedFile('p.png', b'img', 'image/png'))
        image_path = image.image.path
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            delete_account(user)
        self.assertTrue(os.path.exists(path))
        self.assertTrue(os.path.exists(image_path))   # project files also wait for the commit
        for cb in callbacks:
            cb()
        self.assertFalse(os.path.exists(path))
        self.assertFalse(os.path.exists(image_path))

    def test_cannot_delete_another_user(self):
        victim = self.make_user('victim', 'v@example.com')
        attacker = self.make_user('attacker', 'a@example.com')
        self.client.force_login(attacker)
        self.client.post(reverse('delete_account'), {'password': PASSWORD})
        self.assertTrue(User.objects.filter(pk=victim.pk).exists())
        self.assertFalse(User.objects.filter(pk=attacker.pk).exists())


class StaticPagesTests(TestCase):
    def test_privacy_and_terms(self):
        self.assertContains(self.client.get(reverse('privacy')), 'Privacy')
        self.assertContains(self.client.get(reverse('terms')), 'Terms')
