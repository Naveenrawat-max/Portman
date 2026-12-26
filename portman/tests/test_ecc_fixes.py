"""Smaller fixes from the ECC review round: each test pins one behaviour."""
import datetime
import io
import tempfile
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from portman import models as m
from portman.services import accounts, sharing
from portman.services.images import process_image
from django.core.exceptions import ValidationError

from .helpers import PASSWORD as PW

D = datetime.date


class TempMedia:
    """Mixin: uploads go to a throwaway folder, never the real media directory."""

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=tmp.name))


def png_bytes(fmt='PNG'):
    buf = io.BytesIO()
    Image.new('RGB', (8, 8), 'red').save(buf, fmt)
    return buf.getvalue()


class SettingsTests(SimpleTestCase):
    def test_db_health_checks_on(self):
        self.assertTrue(settings.DATABASES['default']['CONN_HEALTH_CHECKS'])

    def test_smtp_timeout_default_is_set_when_smtp_configured(self):
        import os
        import subprocess
        import sys
        env = dict(os.environ, SECRET_KEY='x', POSTGRES_URL='sqlite:///x.sqlite3', EMAIL_HOST='smtp.invalid')
        env.pop('EMAIL_TIMEOUT', None)
        out = subprocess.run(
            [sys.executable, '-c',
             'import os;os.environ["DJANGO_SETTINGS_MODULE"]="Portfolio.settings";'
             'from django.conf import settings;print(settings.EMAIL_TIMEOUT)'],
            env=env, capture_output=True, text=True,
            cwd=str(settings.BASE_DIR))
        self.assertEqual(out.stdout.strip().splitlines()[-1], '10', out.stderr)


class ShareExpiryTests(TestCase):
    def test_far_future_custom_date_is_rejected_not_overflow(self):
        now = timezone.now()
        with self.assertRaises(ValueError):
            sharing.expiry_from_choice('custom', D(9999, 12, 31), now)

    def test_date_within_five_years_ok(self):
        now = timezone.now()
        value = sharing.expiry_from_choice('custom', timezone.localdate(now) + datetime.timedelta(days=365), now)
        self.assertGreater(value, now)

    def test_disabled_links_are_not_matched(self):
        user = User.objects.create_user('amy-lee', 'a@example.com', PW)
        link = sharing.create_link(user.profile, None)
        self.assertEqual(sharing.match_key(user.profile, link.key), link)
        link.active = False
        link.save()
        self.assertIsNone(sharing.match_key(user.profile, link.key))


class ImageDecoderTests(TestCase):
    def test_eps_disguised_as_jpg_never_reaches_its_decoder(self):
        eps = b'%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\nshowpage\n'
        with mock.patch('PIL.EpsImagePlugin.Ghostscript') as ghostscript:
            with self.assertRaises(ValidationError):
                process_image(SimpleUploadedFile('a.jpg', eps, 'image/jpeg'))
        ghostscript.assert_not_called()

    def test_real_png_still_works(self):
        out = process_image(SimpleUploadedFile('a.png', png_bytes(), 'image/png'))
        self.assertTrue(out.name.endswith('.png'))


class SignalTests(TempMedia, TestCase):
    def test_active_user_gets_verified_profile(self):
        self.assertTrue(User.objects.create_user('amy-lee', 'a@example.com', PW).profile.email_verified)

    def test_inactive_user_gets_unverified_profile(self):
        user = User.objects.create_user('inactive-one', 'i@example.com', PW, is_active=False)
        self.assertFalse(user.profile.email_verified)

    def test_unsuspend_works_for_account_made_outside_signup(self):
        from portman.services import moderation
        su = User.objects.create_superuser('boss', 'boss@example.com', PW)
        moderation.suspend_user(su)
        self.assertTrue(moderation.unsuspend_user(User.objects.get(pk=su.pk)))

    def test_loaddata_style_raw_save_makes_no_profile(self):
        from django.db.models.signals import post_save
        user = User(username='raw-one')
        post_save.send(sender=User, instance=user, created=True, raw=True)
        self.assertFalse(m.Profile.objects.filter(username='raw-one').exists())

    def test_image_file_removed_only_after_commit(self):
        user = User.objects.create_user('amy-lee', 'a@example.com', PW)
        project = m.Project.objects.create(profile=user.profile, title='t', description='d',
                                           tools_used='x', start_date=D(2020, 1, 1))
        image = m.ProjectImage.objects.create(
            project=project, image=SimpleUploadedFile('p.png', png_bytes(), 'image/png'))
        storage, name = image.image.storage, image.image.name
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            image.delete()
            self.assertTrue(storage.exists(name))
        self.assertEqual(len(callbacks), 1)
        callbacks[0]()
        self.assertFalse(storage.exists(name))


class FindUserTests(TestCase):
    def test_exact_case_wins_over_case_insensitive_match(self):
        upper = User.objects.create_user('Bob', 'b1@example.com', PW)
        lower = User.objects.create_user('bob', 'b2@example.com', PW)
        self.assertEqual(accounts.find_user('bob'), lower)
        self.assertEqual(accounts.find_user('Bob'), upper)
        self.assertEqual(accounts.find_user('BOB'), upper)   # falls back to the first


class SignupNameTests(TestCase):
    def post(self, name):
        cache.clear()
        return self.client.post(reverse('register'), {
            'name': name, 'username': 'jane-doe', 'email': 'jane@example.com',
            'password1': PW, 'password2': PW, 'accept_terms': 'on'})

    def test_links_and_markup_in_name_are_rejected(self):
        for bad in ('https://evil.example/claim-your-prize', 'a@b.c', 'x\\y', '<b>x</b>', 'bad\x07name'):
            resp = self.post(bad)
            self.assertEqual(resp.status_code, 200, bad)
            self.assertEqual(mail.outbox, [])
        self.assertFalse(User.objects.exists())

    def test_normal_names_pass(self):
        for good in ('Jane Doe', "Zoë O'Brien-Smith", 'Łukasz Dvořák'):
            User.objects.all().delete()
            self.assertEqual(self.post(good).status_code, 302, good)


class ResendPerAddressTests(TestCase):
    def test_few_mails_per_address_across_ips(self):
        cache.clear()
        user = User.objects.create_user('pending', 'pending@example.com', PW, is_active=False)
        for i in range(8):
            resp = self.client.post(reverse('verify_resend'), {'email': 'pending@example.com'},
                                    REMOTE_ADDR=f'10.9.0.{i + 1}')
            self.assertEqual(resp.status_code, 200)   # same answer every time
        self.assertEqual(len(mail.outbox), 3)
        self.assertTrue(user.pk)


class PasswordResetLinkTests(TestCase):
    @override_settings(SITE_URL='https://portman.example')
    def test_link_uses_site_url_not_host_header(self):
        cache.clear()
        User.objects.create_user('amy-lee', 'amy@example.com', PW)
        self.client.post(reverse('forget_password'), {'email': 'amy@example.com'},
                         HTTP_HOST='localhost:6666')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('https://portman.example/reset/', mail.outbox[0].body)
        self.assertNotIn('6666', mail.outbox[0].body)


class DashboardCacheTests(TestCase):
    def test_dashboard_pages_are_not_cached(self):
        user = User.objects.create_user('amy-lee', 'amy@example.com', PW)
        self.client.force_login(user)
        for name in ('dashboard', 'edit_profile'):
            cc = self.client.get(reverse(name))['Cache-Control']
            self.assertIn('no-store', cc, name)


class CaptionTests(TempMedia, TestCase):
    def test_nul_in_caption_is_dropped(self):
        user = User.objects.create_user('amy-lee', 'amy@example.com', PW)
        project = m.Project.objects.create(profile=user.profile, title='t', description='d',
                                           tools_used='x', start_date=D(2020, 1, 1))
        self.client.force_login(user)
        self.client.post(reverse('add_project_image'), {
            'project': project.pk, 'caption': 'a\x00b',
            'image': SimpleUploadedFile('p.png', png_bytes(), 'image/png')})
        self.assertEqual(project.images.get().caption, 'ab')

    def test_upload_rate_limit(self):
        cache.clear()
        user = User.objects.create_user('amy-lee', 'amy@example.com', PW)
        project = m.Project.objects.create(profile=user.profile, title='t', description='d',
                                           tools_used='x', start_date=D(2020, 1, 1))
        self.client.force_login(user)
        for _ in range(31):
            self.client.post(reverse('add_project_image'), {'project': project.pk})
        resp = self.client.post(reverse('add_project_image'), {'project': project.pk}, follow=True)
        self.assertContains(resp, 'Too many uploads')


class InvalidProfileFormTests(TestCase):
    def test_invalid_form_does_not_show_unsaved_photo(self):
        user = User.objects.create_user('amy-lee', 'amy@example.com', PW)
        self.client.force_login(user)
        resp = self.client.post(reverse('edit_profile'), {
            'full_name': 'A', 'headline': 'x' * 500, 'remote_preference': 'any',
            'salary_currency': 'USD',
            'profile_picture': SimpleUploadedFile('p.png', png_bytes(), 'image/png')})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.context['profile'].profile_picture)


class ShareLinkRaceTests(TestCase):
    def test_cap_is_checked_under_the_profile_lock(self):
        user = User.objects.create_user('amy-lee', 'amy@example.com', PW)
        for _ in range(sharing.MAX_ACTIVE_LINKS):
            sharing.create_link(user.profile, None)
        self.client.force_login(user)
        self.client.post(reverse('share_create'), {'expiry': 'never'})
        self.assertEqual(user.profile.share_links.filter(active=True).count(), sharing.MAX_ACTIVE_LINKS)


class PinnedBehaviourTests(TempMedia, TestCase):
    """Behaviours the mutation review found nothing guarding."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.user = User.objects.create_user('amy-lee', 'amy@example.com', PW)
        self.profile = self.user.profile

    def test_first_published_at_set_once_and_kept(self):
        m.Profile.objects.filter(pk=self.profile.pk).update(visibility='hidden')
        self.client.force_login(self.user)
        self.client.post(reverse('set_visibility'), {'visibility': 'open'})
        first = m.Profile.objects.get(pk=self.profile.pk).first_published_at
        self.assertIsNotNone(first)
        self.client.post(reverse('set_visibility'), {'visibility': 'hidden'})
        self.client.post(reverse('set_visibility'), {'visibility': 'open'})
        self.assertEqual(m.Profile.objects.get(pk=self.profile.pk).first_published_at, first)

    def test_verification_sets_verified_at(self):
        from portman.services import verification
        pending = User.objects.create_user('pending', 'p@example.com', PW, is_active=False)
        self.assertIsNone(pending.profile.verified_at)
        verification.mark_verified(pending)
        pending.profile.refresh_from_db()
        self.assertIsNotNone(pending.profile.verified_at)
        stamp = pending.profile.verified_at
        verification.mark_verified(pending)
        pending.profile.refresh_from_db()
        self.assertEqual(pending.profile.verified_at, stamp)

    def test_turned_off_and_expired_link_is_not_reported_as_expired(self):
        from django.contrib.auth.models import AnonymousUser
        from portman.services import visibility
        link = sharing.create_link(self.profile, timezone.now() - datetime.timedelta(days=1))
        link.active = False
        link.save()
        access = visibility.decide(self.profile, AnonymousUser(), link.key, False, timezone.now())
        self.assertFalse(access.expired)
        self.assertFalse(access.full)

    def test_expired_but_active_link_is_reported_as_expired(self):
        from django.contrib.auth.models import AnonymousUser
        from portman.services import visibility
        link = sharing.create_link(self.profile, timezone.now() - datetime.timedelta(days=1))
        access = visibility.decide(self.profile, AnonymousUser(), link.key, False, timezone.now())
        self.assertTrue(access.expired)

    def test_custom_expiry_of_today_is_rejected(self):
        now = timezone.now()
        with self.assertRaises(ValueError):
            sharing.expiry_from_choice('custom', timezone.localdate(now), now)

    def test_salary_currency_is_upper_cased(self):
        self.client.force_login(self.user)
        self.client.post(reverse('edit_profile'), {
            'full_name': 'A', 'remote_preference': 'any', 'salary_currency': 'eur'})
        self.assertEqual(m.Profile.objects.get(pk=self.profile.pk).salary_currency, 'EUR')

    def test_new_project_images_go_to_the_end(self):
        project = m.Project.objects.create(profile=self.profile, title='t', description='d',
                                           tools_used='x', start_date=D(2020, 1, 1))
        self.client.force_login(self.user)
        for _ in range(3):
            self.client.post(reverse('add_project_image'), {
                'project': project.pk, 'image': SimpleUploadedFile('p.png', png_bytes(), 'image/png')})
        self.assertEqual(list(project.images.values_list('position', flat=True)), [0, 1, 2])


class RealCompletenessTests(TestCase):
    def test_a_really_complete_profile_scores_100(self):
        from portman.services.completeness import compute
        user = User.objects.create_user('amy-lee', 'amy@example.com', PW)
        p = user.profile
        p.profile_picture, p.headline, p.bio, p.location = 'profiles/x.png', 'Dev', 'Bio', 'Paris'
        p.github = 'https://github.com/amy'
        p.save()
        m.WorkExperience.objects.create(profile=p, company_name='A', position='B', start_date=D(2020, 1, 1))
        m.Project.objects.create(profile=p, title='t', description='d', tools_used='x', start_date=D(2020, 1, 1))
        m.Education.objects.create(user_profile=p, school_name='S', degree='D', start_date=2010, end_date=2014)
        m.Skill.objects.create(profile=p, name='Py', level='Expert')
        m.Certification.objects.create(profile=p, title='C', organization='O', issue_date=D(2021, 1, 1))
        result = compute(p)
        self.assertEqual(result.percent, 100)
        self.assertEqual(result.suggestions, [])
