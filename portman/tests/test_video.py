from django.test import SimpleTestCase

from portman.services import video

YT = 'https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ'
LOOM_ID = '0123456789abcdef0123456789abcdef'


class EmbedUrlTests(SimpleTestCase):
    def test_youtube_forms(self):
        for url in ('https://www.youtube.com/watch?v=dQw4w9WgXcQ',
                    'http://youtube.com/watch?t=10&v=dQw4w9WgXcQ',
                    'https://m.youtube.com/watch?v=dQw4w9WgXcQ',
                    'https://youtu.be/dQw4w9WgXcQ?si=abc',
                    'https://www.youtube.com/shorts/dQw4w9WgXcQ',
                    'https://www.youtube.com/live/dQw4w9WgXcQ',
                    'https://www.youtube.com/embed/dQw4w9WgXcQ',
                    'https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ',
                    'HTTPS://WWW.YOUTUBE.COM:443/watch?v=dQw4w9WgXcQ'):
            with self.subTest(url=url):
                self.assertEqual(video.embed_url(url), YT)

    def test_vimeo_forms(self):
        base = 'https://player.vimeo.com/video/76979871'
        self.assertEqual(video.embed_url('https://vimeo.com/76979871'), base + '?dnt=1')
        self.assertEqual(video.embed_url('https://player.vimeo.com/video/76979871'), base + '?dnt=1')
        for url in ('https://vimeo.com/76979871/ab12cd34ef', 'https://player.vimeo.com/video/76979871?h=ab12cd34ef'):
            with self.subTest(url=url):
                self.assertEqual(video.embed_url(url), base + '?h=ab12cd34ef&dnt=1')

    def test_loom_forms(self):
        want = f'https://www.loom.com/embed/{LOOM_ID}'
        for url in (f'https://www.loom.com/share/{LOOM_ID}?sid=x', f'https://loom.com/embed/{LOOM_ID}'):
            with self.subTest(url=url):
                self.assertEqual(video.embed_url(url), want)

    def test_everything_else_is_not_embedded(self):
        for url in (None, '', 'not a url', 'https://example.com/video.mp4',
                    'https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ',
                    'https://evil.com/youtu.be/dQw4w9WgXcQ',
                    'https://youtube.com@evil.com/watch?v=dQw4w9WgXcQ',
                    'https://user@youtube.com/watch?v=dQw4w9WgXcQ',
                    'https://youtube.com:8080/watch?v=dQw4w9WgXcQ',
                    'https://[broken', 'https://youtube.com:abc/watch?v=dQw4w9WgXcQ',
                    'ftp://youtube.com/watch?v=dQw4w9WgXcQ', 'javascript:alert(1)',
                    'https://www.youtube.com/watch?v=short', 'https://www.youtube.com/watch?v=dQw4w9WgXcQx',
                    'https://www.youtube.com/watch?v=dQw4w9WgX"<', 'https://www.youtube.com/watch',
                    'https://www.youtube.com/playlist?list=dQw4w9WgXcQ',
                    'https://youtu.be/dQw4w9WgXcQ/extra', 'https://vimeo.com/channels',
                    'https://vimeo.com/76979871/NOTHEX', 'https://vimeo.com/\u0661\u0662\u0663',
                    'https://www.loom.com/share/abc', f'https://www.loom.com/other/{LOOM_ID}'):
            with self.subTest(url=url):
                self.assertIsNone(video.embed_url(url))
