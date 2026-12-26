import io
import shutil
import tempfile

from django.core.files.base import ContentFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from pypdf import PdfReader

from portman.services import pdf

from .test_pdf_export import PdfBase, text_of


def image_count(data):
    return sum(len(page.images) for page in PdfReader(io.BytesIO(data)).pages)


def picture(fmt='JPEG', size=(300, 400)):
    out = io.BytesIO()
    Image.new('RGB', size, (200, 40, 40)).save(out, fmt)
    return out.getvalue()


class PdfPhotoTests(PdfBase):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)

    def set_photo(self, name='me.jpg', data=None):
        self.p.profile_picture.save(name, ContentFile(data or picture()))

    def export(self, template, **extra):
        r = self.post({'template': template, 'sections': ['work_experience', 'skill'], **extra})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'application/pdf')
        return r.content

    def test_off_by_default(self):
        self.set_photo()
        self.assertFalse(pdf.ExportOptions().include_photo)
        for tpl in ('classic', 'modern', 'compact'):
            with self.subTest(tpl=tpl):
                self.assertEqual(image_count(self.export(tpl)), 0)

    def test_included_in_classic_and_modern_when_ticked(self):
        for fmt, name in (('JPEG', 'a.jpg'), ('PNG', 'a.png'), ('WEBP', 'a.webp')):
            self.set_photo(name, picture(fmt))
            for tpl in ('classic', 'modern'):
                with self.subTest(tpl=tpl, fmt=fmt):
                    data = self.export(tpl, include_photo='on')
                    self.assertEqual(image_count(data), 1)
                    self.assertIn('Jane Doe', text_of(data))
                    self.assertIn('Acme Corp', text_of(data))

    def test_compact_ignores_photo(self):
        self.set_photo()
        self.assertEqual(image_count(self.export('compact', include_photo='on')), 0)

    def test_photo_fits_box_keeping_aspect_ratio(self):
        self.set_photo(data=picture(size=(400, 200)))
        photo = pdf.build_context(self.p, pdf.ExportOptions(include_photo=True))['photo']
        self.assertEqual((photo['width'], photo['height']), (80, 40))
        self.assertTrue(photo['url'].startswith('/media/profiles/'))

    def test_missing_file_does_not_fail(self):
        self.set_photo()
        self.p.profile_picture.storage.delete(self.p.profile_picture.name)
        for tpl in ('classic', 'modern'):
            with self.subTest(tpl=tpl):
                data = self.export(tpl, include_photo='on')
                self.assertEqual(image_count(data), 0)
                self.assertIn('Acme Corp', text_of(data))

    def test_corrupt_or_truncated_file_does_not_fail(self):
        for data in (b'not an image', picture()[:200]):
            self.set_photo(data=data)
            for tpl in ('classic', 'modern'):
                with self.subTest(tpl=tpl, size=len(data)):
                    self.assertEqual(image_count(self.export(tpl, include_photo='on')), 0)

    def test_no_photo_uploaded(self):
        self.assertEqual(image_count(self.export('modern', include_photo='on')), 0)

    def test_path_outside_media_is_not_embedded(self):
        self.p.profile_picture.name = '../../etc/hostname'
        self.assertIsNone(pdf.build_context(self.p, pdf.ExportOptions(include_photo=True))['photo'])

    def test_export_page_has_unticked_option_with_note(self):
        r = self.client.get(reverse('export_pdf'))
        self.assertContains(r, 'name="include_photo"')
        self.assertNotContains(r, 'name="include_photo" value="on" checked')
        self.assertContains(r, 'Compact template leaves the photo out')
