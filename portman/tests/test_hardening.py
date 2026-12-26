"""Fix-round tests for Tasks 2 and 3: image bombs, URL/year validation, queries, share page."""
import datetime
import io
import shutil
import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.storage import FileSystemStorage
from django.db import connection
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from PIL import Image

from portman import models as m
from portman.services import blur, images, sharing
from portman.tests.test_dashboard import SECTIONS, BuilderBase, PW
from portman.tests.test_images import make_image, upload


class ImageBombTests(SimpleTestCase):
    def test_too_many_pixels_rejected_cleanly(self):
        buf = io.BytesIO()
        Image.new('L', (6000, 6000)).save(buf, 'PNG')   # 36M pixels, tiny file
        with self.assertRaises(ValidationError):
            images.process_image(upload(buf.getvalue(), 'b.png', 'image/png'))

    def test_normal_large_image_still_ok(self):
        out = images.process_image(upload(make_image(size=(3000, 2000))))
        self.assertTrue(out.name.endswith('.jpg'))


class UploadViewTests(BuilderBase):
    def test_over_5mb_upload_rejected_at_view_level(self):
        project = self.make('project')
        big = SimpleUploadedFile('p.jpg', b'0' * (5 * 1024 * 1024 + 1), 'image/jpeg')
        self.client.post(reverse('add_project_image'), {'project': project.pk, 'image': big})
        self.assertEqual(project.images.count(), 0)

    def test_photo_over_5mb_rejected(self):
        big = SimpleUploadedFile('p.jpg', b'0' * (5 * 1024 * 1024 + 1), 'image/jpeg')
        resp = self.client.post(reverse('edit_profile'), {'full_name': 'A', 'salary_currency': 'USD',
                                                           'remote_preference': 'any', 'profile_picture': big})
        self.assertEqual(resp.status_code, 200)

    def test_uploaded_filenames_are_randomized(self):
        project = self.make('project')
        self.client.post(reverse('add_project_image'), {
            'project': project.pk, 'image': SimpleUploadedFile('secret-name.jpg', make_image(), 'image/jpeg')})
        self.assertNotIn('secret-name', project.images.get().image.name)

    def test_delete_image_removes_file_once(self):
        project = self.make('project')
        self.client.post(reverse('add_project_image'), {
            'project': project.pk, 'image': SimpleUploadedFile('a.jpg', make_image(), 'image/jpeg')})
        img = project.images.get()
        with mock.patch.object(FileSystemStorage, 'delete', autospec=True) as delete, \
                self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('delete_project_image', args=[img.pk]))
        self.assertEqual(delete.call_count, 1)

    def test_legacy_gallery_route_removed(self):
        with self.assertRaises(NoReverseMatch):
            reverse('add_gallery_image')


class DashboardQueryTests(BuilderBase):
    def count(self):
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(self.client.get(reverse('dashboard')).status_code, 200)
        return len(ctx)

    def test_queries_do_not_grow_with_projects_and_images(self):
        def project_with_images(n):
            proj = self.make('project', title=f'P{n}')
            for i in range(3):
                m.ProjectImage.objects.create(
                    project=proj, image=SimpleUploadedFile(f'{n}{i}.png', make_image('PNG'), 'image/png'))
        project_with_images(0)
        one = self.count()
        for n in range(1, 6):
            project_with_images(n)
        self.assertLessEqual(self.count(), one)


class FeaturedTests(BuilderBase):
    def setUp(self):
        super().setUp()
        self.data = SECTIONS['project'][1]
        for i in range(3):
            self.make('project', title=f'F{i}', featured=True)
        self.fourth = self.make('project', title='Plain')

    def test_fourth_featured_via_edit_rejected(self):
        resp = self.client.post(reverse('edit_project', args=[self.fourth.pk]),
                                {**self.data, 'title': 'Plain', 'featured': 'on'})
        self.assertEqual(resp.status_code, 200)
        self.fourth.refresh_from_db()
        self.assertFalse(self.fourth.featured)

    def test_unfeature_then_feature_another(self):
        first = self.user.profile.projects.filter(featured=True).first()
        self.client.post(reverse('edit_project', args=[first.pk]), {**self.data, 'title': first.title})
        first.refresh_from_db()
        self.assertFalse(first.featured)
        resp = self.client.post(reverse('edit_project', args=[self.fourth.pk]),
                                {**self.data, 'title': 'Plain', 'featured': 'on'})
        self.assertEqual(resp.status_code, 302)


class FormValidationTests(BuilderBase):
    def test_certification_expiry_before_issue_rejected(self):
        data = {**SECTIONS['certification'][1], 'issue_date': '2022-01-01', 'expiration_date': '2021-01-01'}
        self.assertEqual(self.client.post(reverse('add_certification'), data).status_code, 200)
        self.assertFalse(self.user.profile.certifications.exists())

    def test_education_years_validated_server_side(self):
        base = SECTIONS['education'][1]
        for over in ({'start_date': '1900'}, {'end_date': '2200'}, {'start_date': '2019', 'end_date': '2015'}):
            with self.subTest(over=over):
                resp = self.client.post(reverse('add_education'), {**base, **over})
                self.assertEqual(resp.status_code, 200)
        self.assertFalse(self.user.profile.education.exists())
        self.assertEqual(self.client.post(reverse('add_education'), base).status_code, 302)

    def test_every_url_field_is_http_https_only(self):
        for key, field in (('project', 'live_url'), ('project', 'repository_url'),
                           ('certification', 'credential_url'), ('publication', 'link'),
                           ('link', 'url')):
            with self.subTest(field=field):
                data = {**SECTIONS[key][1], field: 'ftp://example.com/x'}
                self.assertEqual(self.client.post(reverse(f'add_{key}'), data).status_code, 200)
                data = {**SECTIONS[key][1], field: 'javascript:alert(1)'}
                self.assertEqual(self.client.post(reverse(f'add_{key}'), data).status_code, 200)
        for field in ('github', 'linkedin', 'website'):
            with self.subTest(field=field):
                resp = self.client.post(reverse('edit_profile'), {
                    'full_name': 'A', 'salary_currency': 'USD', 'remote_preference': 'any',
                    field: 'ftp://example.com/x'})
                self.assertEqual(resp.status_code, 200)


class CompletenessQueryTests(TestCase):
    def test_constant_small_query_count(self):
        from portman.services.completeness import compute
        profile = User.objects.create_user('meter2', 'm2@example.com', PW).profile
        with CaptureQueriesContext(connection) as ctx:
            compute(profile)
        self.assertLessEqual(len(ctx), 2)


# --- Task 3 ------------------------------------------------------------------
class ShareHardeningTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'j@example.com', PW)
        self.p = self.user.profile
        self.client.force_login(self.user)

    def test_share_page_is_never_cached(self):
        cc = self.client.get(reverse('share'))['Cache-Control']
        self.assertIn('no-store', cc)

    def test_copy_buttons_work_without_alpine(self):
        self.p.visibility = 'open'
        self.p.save()
        link = sharing.create_link(self.p, None)
        body = self.client.get(reverse('share')).content.decode()
        self.assertNotIn('x-data', body)
        self.assertNotIn('@click', body)
        self.assertIn(f'data-copy="http://testserver/jane-doe/?k={link.key}"', body)
        self.assertIn('data-copy="http://testserver/jane-doe/"', body)
        self.assertIn('navigator.clipboard', body)

    def test_head_request_works_on_public_page(self):
        self.p.visibility = 'open'
        self.p.save()
        self.assertEqual(self.client.head('/jane-doe/').status_code, 200)

    def test_disabled_link_shows_card_not_profile(self):
        self.p.bio = 'Distinctive-bio-text'
        self.p.headline = 'Distinctive-headline'
        self.p.save()
        link = sharing.create_link(self.p, None)
        link.active = False
        link.save()
        self.client.logout()
        r = self.client.get(f'/jane-doe/?k={link.key}')
        self.assertContains(r, 'This profile is hidden')
        self.assertNotContains(r, 'Distinctive-bio-text')


class CustomExpiryDstTests(SimpleTestCase):
    @override_settings(TIME_ZONE='America/Havana', USE_TZ=True)
    def test_end_of_day_near_midnight_dst_gap(self):
        timezone.activate('America/Havana')
        self.addCleanup(timezone.deactivate)
        now = timezone.make_aware(datetime.datetime(2027, 3, 1, 12, 0))
        day = datetime.date(2027, 3, 13)   # Cuba springs forward at 00:00 on the 14th
        exp = sharing.expiry_from_choice('custom', day, now)
        local = timezone.localtime(exp)
        self.assertEqual((local.date(), local.hour, local.minute), (day, 23, 59))

    def test_normal_zone(self):
        now = timezone.now()
        day = timezone.localdate(now) + datetime.timedelta(days=3)
        exp = sharing.expiry_from_choice('custom', day, now)
        self.assertEqual(timezone.localtime(exp).date(), day)


class BlurHardeningTests(TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.enterContext(override_settings(MEDIA_ROOT=tmp))
        cache.clear()
        self.p = User.objects.create_user('jane-doe', 'j@example.com', PW).profile

    def test_cache_key_is_hashed_and_memcached_safe(self):
        self.p.profile_picture.save('my face.png', SimpleUploadedFile('f.png', make_image('PNG'), 'image/png'))
        keys = []
        real_get = cache.get
        with mock.patch.object(cache, 'get', side_effect=lambda k, *a: keys.append(k) or real_get(k, *a)):
            blur.blurred_data_uri(self.p)
        self.assertTrue(keys)
        for k in keys:
            self.assertNotIn(' ', k)
            self.assertNotIn('my', k)

    def test_unreadable_image_is_cached_as_failure(self):
        self.p.profile_picture.name = 'profiles/missing.png'
        with mock.patch.object(blur, '_render', side_effect=OSError('boom')) as render:
            self.assertIsNone(blur.blurred_data_uri(self.p))
            self.assertIsNone(blur.blurred_data_uri(self.p))
        self.assertEqual(render.call_count, 1)

    def test_programming_errors_are_not_swallowed(self):
        self.p.profile_picture.name = 'profiles/x.png'
        with mock.patch.object(blur, '_render', side_effect=KeyError('bug')):
            with self.assertRaises(KeyError):
                blur.blurred_data_uri(self.p)


class TemplateTests(TestCase):
    def test_500_page_is_standalone(self):
        html = render_to_string('500.html')
        self.assertIn('Something went wrong', html)
        self.assertNotIn('/static/', html)
        self.assertNotIn('<link', html)
        self.assertNotIn('tailwind', html.lower())

    def test_no_dead_nav_links_or_fake_notifications(self):
        html = self.client.get(reverse('home')).content.decode()
        for text in ('Calendar', 'new followers', 'liked your photo', 'New comment on your post', 'Notifications'):
            self.assertNotIn(text, html)
        self.assertNotIn('>Projects<', html)
