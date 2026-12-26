import io

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image

from portman.services import images


def make_image(fmt='JPEG', size=(40, 30), exif=False, mode='RGB'):
    img = Image.new(mode, size, (200, 10, 10) if mode == 'RGB' else 0)
    buf = io.BytesIO()
    kwargs = {}
    if exif:
        e = Image.Exif()
        e[0x010F] = 'TestCam'
        gps = e.get_ifd(0x8825)
        gps[1] = 'N'
        gps[2] = (12.0, 30.0, 0.0)
        gps[3] = 'E'
        gps[4] = (77.0, 40.0, 0.0)
        kwargs['exif'] = e
    img.save(buf, fmt, **kwargs)
    return buf.getvalue()


def upload(data, name='a.jpg', ctype='image/jpeg'):
    return SimpleUploadedFile(name, data, content_type=ctype)


class ProcessImageTests(SimpleTestCase):
    def test_gps_and_exif_are_stripped(self):
        raw = make_image(exif=True)
        self.assertTrue(Image.open(io.BytesIO(raw)).getexif().get_ifd(0x8825))
        out = images.process_image(upload(raw))
        img = Image.open(io.BytesIO(out.read()))
        self.assertEqual(len(img.getexif()), 0)
        self.assertFalse(img.getexif().get_ifd(0x8825))

    def test_accepts_jpg_png_webp(self):
        for fmt, ext in (('JPEG', 'jpg'), ('PNG', 'png'), ('WEBP', 'webp')):
            out = images.process_image(upload(make_image(fmt), f'x.{ext}'))
            self.assertTrue(out.name.endswith(f'.{ext}'), out.name)

    def test_rejects_gif(self):
        with self.assertRaises(ValidationError):
            images.process_image(upload(make_image('GIF', mode='P'), 'a.gif', 'image/gif'))

    def test_rejects_non_image_with_image_name(self):
        with self.assertRaises(ValidationError):
            images.process_image(upload(b'<?php echo 1; ?>', 'a.jpg'))

    def test_rejects_over_5mb(self):
        big = upload(b'0' * (5 * 1024 * 1024 + 1))
        with self.assertRaises(ValidationError):
            images.process_image(big)

    def test_random_filename(self):
        a = images.process_image(upload(make_image(), 'me.jpg'))
        b = images.process_image(upload(make_image(), 'me.jpg'))
        self.assertNotEqual(a.name, b.name)
        self.assertNotIn('me', a.name)

    def test_large_images_are_downscaled(self):
        out = images.process_image(upload(make_image(size=(3000, 1000))))
        self.assertLessEqual(max(Image.open(io.BytesIO(out.read())).size), images.MAX_DIMENSION)
