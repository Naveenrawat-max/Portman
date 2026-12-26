import datetime
import io
import os
import tempfile
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.forms import modelform_factory
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from PIL import Image

from Portfolio.storage_config import supabase_storage
from portman import models as m
from portman.services import blur, media, pdf
from portman.services.images import process_image
from portman.storage import StorageError, SupabaseStorage

from .helpers import PASSWORD

VALUES = {'SUPABASE_S3_ENDPOINT': 'https://abc.storage.supabase.co/storage/v1/s3',
          'SUPABASE_S3_REGION': 'us-east-1', 'SUPABASE_S3_ACCESS_KEY_ID': 'id',
          'SUPABASE_S3_SECRET_ACCESS_KEY': 'key', 'SUPABASE_BUCKET': 'media'}
REMOTE = {'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage'},
          'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}}


def picture(size=(2000, 1000), fmt='JPEG'):
    buf = io.BytesIO()
    Image.new('RGB', size, 'red').save(buf, fmt)
    return buf.getvalue()


class Config(SimpleTestCase):
    def build(self):
        return SupabaseStorage(**supabase_storage(VALUES)['OPTIONS'])

    def test_pictures_are_served_from_the_public_bucket_without_a_signature(self):
        self.assertEqual(self.build().url('profiles/a b.jpg'),
                         'https://abc.supabase.co/storage/v1/object/public/media/profiles/a%20b.jpg')

    def test_uploads_are_cacheable(self):
        self.assertIn('max-age=604800', self.build().object_parameters['CacheControl'])

    def test_half_a_configuration_is_refused(self):
        with self.assertRaisesMessage(ImproperlyConfigured, 'SUPABASE_BUCKET'):
            supabase_storage({**VALUES, 'SUPABASE_BUCKET': ''})

    def test_plain_http_is_refused(self):
        with self.assertRaises(ImproperlyConfigured):
            supabase_storage({**VALUES, 'SUPABASE_S3_ENDPOINT': 'http://abc.supabase.co/s3'})

    def test_any_failure_while_saving_becomes_a_storage_error(self):
        # Django asks whether the name is free before uploading; that call can fail too.
        for target in ('exists', '_save'):
            free = mock.patch('storages.backends.s3.S3Storage.exists', return_value=False)
            broken = mock.patch(f'storages.backends.s3.S3Storage.{target}', side_effect=RuntimeError)
            with free, broken, self.assertLogs('portman.storage', 'WARNING'), self.assertRaises(StorageError):
                self.build().save('x', ContentFile(b'1'))


class Sizes(SimpleTestCase):
    def test_dimension_limit(self):
        out = process_image(SimpleUploadedFile('a.jpg', picture(), 'image/jpeg'), 800)
        self.assertEqual(Image.open(out).size, (800, 400))


@override_settings(STORAGES=REMOTE)
class Remote(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache_dir = os.path.join(tmp.name, 'cache')
        self.media_dir = os.path.join(tmp.name, 'media')
        self.enterContext(override_settings(MEDIA_CACHE_ROOT=self.cache_dir, MEDIA_ROOT=self.media_dir))
        self.user = User.objects.create_user('pic', 'pic@example.com', PASSWORD)
        self.profile = self.user.profile
        self.profile.profile_picture.save('me.jpg', ContentFile(picture((40, 40))), save=True)

    def test_downloaded_once(self):
        with mock.patch.object(type(default_storage._wrapped if hasattr(default_storage, '_wrapped')
                                    else default_storage), '_open', autospec=True,
                               side_effect=lambda s, name, mode='rb': ContentFile(picture((40, 40)))) as opened:
            self.assertIsNotNone(blur._render(self.profile.profile_picture))
            self.assertIsNotNone(media.local_path(self.profile.profile_picture))
        self.assertEqual(opened.call_count, 1)

    def test_pdf_photo_is_read_from_the_local_copy(self):
        photo = pdf._photo(self.profile, pdf.ExportOptions(template=pdf.PHOTO_TEMPLATES[0], include_photo=True))
        self.assertTrue(photo['url'].startswith(media.CACHE_URL))
        self.assertTrue(os.path.isfile(pdf.link_callback(photo['url'], '')))
        self.assertIsNone(pdf.link_callback(media.CACHE_URL + '../../etc/passwd', ''))

    def test_missing_file_is_left_out(self):
        default_storage.delete(self.profile.profile_picture.name)
        with self.assertLogs('portman.services.media', 'WARNING'):
            self.assertIsNone(media.local_path(self.profile.profile_picture))

    def test_sync_uploads_repo_pictures_once_under_the_same_name(self):
        os.makedirs(os.path.join(self.media_dir, 'profiles'))
        with open(os.path.join(self.media_dir, 'profiles', 'old.jpg'), 'wb') as fh:
            fh.write(picture((3000, 1500)))
        m.Profile.objects.filter(pk=self.profile.pk).update(profile_picture='profiles/old.jpg')
        out = io.StringIO()
        call_command('sync_media', stdout=out)
        call_command('sync_media', stdout=out)
        self.assertIn('Copied 1 pictures', out.getvalue())
        self.assertIn('Copied 0 pictures', out.getvalue())
        with default_storage.open('profiles/old.jpg') as fh:
            self.assertEqual(Image.open(fh).size, (800, 400))


class LocalSync(SimpleTestCase):
    def test_nothing_to_do_without_remote_storage(self):
        out = io.StringIO()
        call_command('sync_media', stdout=out)
        self.assertIn('nothing to copy', out.getvalue())


@override_settings(STORAGES=REMOTE)
class RemotePdf(TestCase):
    def test_export_with_a_stored_photo_renders(self):
        with tempfile.TemporaryDirectory() as cache_dir, override_settings(MEDIA_CACHE_ROOT=cache_dir):
            profile = User.objects.create_user('pdf', 'pdf@example.com', PASSWORD).profile
            profile.profile_picture.save('me.jpg', ContentFile(picture((40, 40))), save=True)
            options = pdf.ExportOptions(template=pdf.PHOTO_TEMPLATES[0], include_photo=True)
            with_photo = pdf.build_resume_pdf(profile, options)
            without = pdf.build_resume_pdf(profile, pdf.ExportOptions(template=pdf.PHOTO_TEMPLATES[0]))
        self.assertIn(b'/Image', with_photo)
        self.assertNotIn(b'/Subtype /Image', without)


@override_settings(STORAGES=REMOTE)
class FailedUpload(TransactionTestCase):   # real commits, as in production
    def setUp(self):
        self.user = User.objects.create_user('up', 'up@example.com', PASSWORD)
        self.profile = self.user.profile

    def test_upload_failure_shows_a_message(self):
        project = m.Project.objects.create(profile=self.profile, title='P', start_date=datetime.date(2024, 1, 1))
        self.client.force_login(self.user)
        self.profile.email_verified = True
        self.profile.save()
        with mock.patch('django.core.files.storage.InMemoryStorage._save', side_effect=StorageError):
            response = self.client.post(reverse('add_project_image'), {
                'project': project.pk, 'image': SimpleUploadedFile('p.jpg', picture(), 'image/jpeg')})
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)
        self.assertEqual(project.images.count(), 0)



class Deletions(TestCase):
    def test_failed_delete_is_recorded_and_retried(self):
        storage = SupabaseStorage(**supabase_storage(VALUES)['OPTIONS'])
        with mock.patch('storages.backends.s3.S3Storage.delete', side_effect=RuntimeError) as broken, \
                self.assertLogs('portman.storage', 'WARNING') as logs:
            storage.delete('profiles/a.jpg')
            storage.delete('profiles/b.jpg')   # not tried again straight away
        self.assertEqual(broken.call_count, 1)
        self.assertIn('profiles/a.jpg', logs.output[0])
        self.assertEqual(m.StorageDeletion.objects.count(), 2)
        with override_settings(STORAGES=REMOTE):
            call_command('retry_deletions', stdout=io.StringIO())
        self.assertEqual(m.StorageDeletion.objects.count(), 0)


class BrokenStorage(SimpleTestCase):
    def test_slow_storage_is_given_up_quickly(self):
        config = supabase_storage(VALUES)['OPTIONS']['client_config']
        self.assertLessEqual((config.connect_timeout + config.read_timeout)
                             * config.retries['total_max_attempts'], 25)


@override_settings(STORAGES=REMOTE)
class AdminAndSync(TestCase):
    def test_admin_photo_is_resized_and_renamed(self):
        admin = User.objects.create_superuser('boss', 'boss@example.com', PASSWORD)
        from portman.admin import ProfileAdminForm
        Form = modelform_factory(m.Profile, form=ProfileAdminForm, fields=['profile_picture'])
        form = Form(files={'profile_picture': SimpleUploadedFile('me.jpg', picture(), 'image/jpeg')},
                                instance=admin.profile)
        form.full_clean()
        cleaned = form.cleaned_data['profile_picture']
        self.assertNotEqual(cleaned.name, 'me.jpg')
        self.assertEqual(Image.open(cleaned).size, (800, 400))

    def test_sync_fails_the_build_when_nothing_can_be_copied(self):
        profile = User.objects.create_user('s', 's@example.com', PASSWORD).profile
        m.Profile.objects.filter(pk=profile.pk).update(profile_picture='profiles/old.jpg')
        with tempfile.TemporaryDirectory() as root, override_settings(MEDIA_ROOT=root), \
                mock.patch('django.core.files.storage.InMemoryStorage.exists', side_effect=RuntimeError):
            os.makedirs(os.path.join(root, 'profiles'))
            with open(os.path.join(root, 'profiles', 'old.jpg'), 'wb') as fh:
                fh.write(picture((10, 10)))
            with self.assertRaises(CommandError):
                call_command('sync_media', stdout=io.StringIO(), stderr=io.StringIO())
