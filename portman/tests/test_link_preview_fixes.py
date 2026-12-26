"""Review fixes for link previews: wall-clock deadline, charsets, maintenance, limits, claims."""
import datetime
import io
import socket
import tempfile
import threading
import time
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.signals import request_finished
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from PIL import Image

from portman import models as m
from portman.services import images, link_fetch as lf, link_previews as lp
from portman.tests.helpers import PASSWORD as PW
from portman.tests.test_images import make_image
from portman.tests.test_link_fetch import FakeResp, Net, html_resp

DAY = datetime.date(2024, 1, 1)


class DripServer:
    """A real local TCP server: sends `head` at once, then `drip` one byte every 0.1 s."""

    def __init__(self, head, drip):
        self.head, self.drip = head, drip
        self.stop = threading.Event()

    def __enter__(self):
        self.sock = socket.create_server(('127.0.0.1', 0))
        self.port = self.sock.getsockname()[1]
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()
        return self

    def serve(self):
        try:
            conn, _ = self.sock.accept()
            with conn:
                conn.recv(4096)
                conn.sendall(self.head)
                for byte in self.drip:
                    if self.stop.wait(0.1):
                        return
                    conn.sendall(bytes([byte]))
        except OSError:
            pass

    def __exit__(self, *exc):
        self.stop.set()
        self.sock.close()
        self.thread.join(2)


class WallClockDeadline(SimpleTestCase):
    def fetch(self, head, drip, scheme='http'):
        with DripServer(head, drip) as server:
            target = lf.Target(scheme, 'drip.example', server.port, '127.0.0.1', '/',
                               f'{scheme}://drip.example/')
            with mock.patch.object(lf, 'validate_url', return_value=target), \
                    mock.patch.object(lf, 'TOTAL_DEADLINE', 1.0):
                started = time.monotonic()
                result = lf.fetch_preview(target.url)
                elapsed = time.monotonic() - started
        self.assertLess(elapsed, 2.0)
        self.assertEqual(result.status, 'failed')

    def test_dripped_headers(self):
        self.fetch(b'HTTP/1.1 200 OK\r\nX-Slow: ', b'a' * 300)

    def test_dripped_body_with_length(self):
        self.fetch(b'HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 9000\r\n\r\n<head>', b'a' * 300)

    def test_dripped_body_without_length_is_not_taken_as_complete(self):
        self.fetch(b'HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\n\r\n<title>x', b'a' * 300)

    def test_dripped_chunked_body(self):
        self.fetch(b'HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nTransfer-Encoding: chunked\r\n\r\n1000\r\n',
                   b'a' * 300)

    def test_dripped_tls_handshake(self):
        self.fetch(b'\x16\x03\x03\x40\x00', b'\x02' * 300, scheme='https')


class Charsets(SimpleTestCase):
    def test_codec_outside_the_allow_list_is_never_used(self):
        for name in ('punycode', 'idna', 'unicode_escape', 'rot13', 'utf-7', 'nonsense'):
            body = f'<meta charset="{name}"><title>caf\u00e9 +AGE-</title>'.encode()
            self.assertEqual(lf._decode(body), body.decode('utf-8'), name)

    def test_common_charsets_still_work(self):
        for name, text in (('shift_jis', '\u65e5\u672c'), ('euc-kr', '\ud55c'), ('windows-1251', '\u043c\u0438\u0440'),
                           ('ISO-8859-1', 'caf\u00e9'), ('gb2312', '\u4e2d'), ('big5', '\u4e2d')):
            body = f'<meta charset="{name}">{text}'.encode(name)
            self.assertIn(text, lf._decode(body), name)


class Addresses(SimpleTestCase):
    def test_extra_ranges_blocked(self):
        for ip in ('fec0::1', '192.88.99.1', '168.63.129.16'):
            self.assertFalse(lf._is_public(ip), ip)

    @override_settings(SITE_URL='https://portman.example', ALLOWED_HOSTS=['app.example', '.corp.example', '*'])
    def test_our_own_hosts_are_never_fetched(self):
        for url in ('https://portman.example/jane/?k=secret', 'http://APP.example./x', 'https://corp.example/',
                    'https://a.corp.example/'):
            with Net({}) as net:
                result = lf.fetch_preview(url)
            self.assertEqual((result.status, result.gone, net.calls), ('blocked', True, []), url)

    @override_settings(SITE_URL='https://portman.example')
    def test_redirect_to_our_own_host_is_refused(self):
        routes = {'http://a.example/': FakeResp(302, {'Location': 'https://portman.example/jane'})}
        with Net(routes) as net:
            self.assertEqual(lf.fetch_preview('http://a.example/').status, 'blocked')
        self.assertEqual(len(net.calls), 1)

    def test_gone_pages_are_flagged(self):
        for code, gone in ((404, True), (410, True), (500, False)):
            with Net({'http://a.example/': FakeResp(code)}):
                self.assertEqual(lf.fetch_preview('http://a.example/').gone, gone, code)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.enterContext(override_settings(MEDIA_ROOT=tempfile.mkdtemp()))
        self.user = User.objects.create_user('jane-doe', 'jane@example.com', PW)
        self.profile = self.user.profile

    def link(self, url):
        return m.CustomLink.objects.create(profile=self.profile, label='x', url=url)

    def row(self, url='https://a.example/', referenced=True, **kwargs):
        if referenced:
            m.CustomLink.objects.bulk_create([m.CustomLink(profile=self.profile, label='x', url=url)])
        return m.LinkPreview.objects.create(url=url, url_hash=lp.url_hash(url), **kwargs)

    def refresh(self, row, result):
        m.LinkPreview.objects.filter(pk=row.pk).update(next_refresh_at=None)
        with mock.patch.object(lf, 'fetch_preview', return_value=result), \
                self.captureOnCommitCallbacks(execute=True):
            lp.refresh_row(row)
        return m.LinkPreview.objects.get(pk=row.pk)

    def good(self, **kw):
        kw.setdefault('image_data', make_image('PNG'))
        return lf.PreviewResult('ok', 'https://a.example/', 'Jane Doe', 'D', 'S', **kw)


class ForgetGonePages(Base):
    def assert_cleared(self, row, image):
        self.assertEqual((row.title, row.description, row.site_name, row.final_url, row.image.name),
                         ('', '', '', '', ''))
        self.assertNotEqual(row.status, 'ok')
        self.assertFalse(m.LinkPreview.image.field.storage.exists(image))

    def test_404_clears_at_once(self):
        row = self.refresh(self.row(), self.good())
        image = row.image.name
        row = self.refresh(row, lf.PreviewResult('failed', gone=True))
        self.assert_cleared(row, image)

    def test_third_consecutive_failure_clears(self):
        row = self.refresh(self.row(), self.good())
        image = row.image.name
        for _ in range(2):
            row = self.refresh(row, lf.PreviewResult('failed'))
            self.assertEqual((row.status, row.title), ('ok', 'Jane Doe'))
        row = self.refresh(row, lf.PreviewResult('failed'))
        self.assert_cleared(row, image)

    def test_any_exception_from_the_image_is_contained(self):
        with mock.patch.object(images, 'make_preview_thumbnail', side_effect=MemoryError):
            row = self.refresh(self.row(), self.good())
        self.assertEqual((row.status, row.image.name), ('ok', ''))


class Claim(Base):
    def test_a_claimed_row_is_not_fetched_twice(self):
        row = self.row()
        calls = []

        def fetch(url):
            calls.append(url)
            lp.refresh_row(m.LinkPreview.objects.get(pk=row.pk))   # a second job arriving meanwhile
            return self.good()
        with mock.patch.object(lf, 'fetch_preview', side_effect=fetch):
            lp.refresh_row(row)
        self.assertEqual(len(calls), 1)
        self.assertEqual(m.LinkPreview.objects.get().status, 'ok')

    def stored_files(self):
        storage = m.LinkPreview.image.field.storage
        return storage.listdir('previews')[1] if storage.exists('previews') else []

    def test_row_deleted_during_fetch_stays_deleted_and_leaves_no_file(self):
        row = self.row()

        def fetch(url):
            m.LinkPreview.objects.all().delete()
            return self.good()
        with mock.patch.object(lf, 'fetch_preview', side_effect=fetch):
            lp.refresh_row(row)
        self.assertEqual(m.LinkPreview.objects.count(), 0)
        self.assertEqual(self.stored_files(), [])

    def test_superseded_job_discards_its_file(self):
        row = self.row()

        def fetch(url):   # "Refresh previews" reset the row and another job claimed it
            m.LinkPreview.objects.update(next_refresh_at=timezone.now() + datetime.timedelta(minutes=9))
            return self.good()
        with mock.patch.object(lf, 'fetch_preview', side_effect=fetch):
            lp.refresh_row(row)
        self.assertEqual(m.LinkPreview.objects.get().title, '')
        self.assertEqual(self.stored_files(), [])


class NewUrlLimit(Base):
    def test_over_the_limit_the_link_is_saved_without_a_row(self):
        with mock.patch.object(lp, 'NEW_URL_LIMIT', 3):
            for i in range(5):
                self.link(f'https://l{i}.example/')
        self.assertEqual(m.CustomLink.objects.count(), 5)
        self.assertEqual(m.LinkPreview.objects.count(), 3)

    def test_the_limit_is_per_user_and_existing_rows_are_free(self):
        other = User.objects.create_user('other-guy', 'o@example.com', PW)
        with mock.patch.object(lp, 'NEW_URL_LIMIT', 1):
            first = self.link('https://one.example/')
            first.save()
            m.CustomLink.objects.create(profile=other.profile, label='y', url='https://two.example/')
        self.assertEqual(m.LinkPreview.objects.count(), 2)

    def test_preview_errors_never_break_a_save(self):
        with mock.patch.object(lp, 'ensure_rows', side_effect=RuntimeError('x')):
            self.link('https://l.example/')
        self.assertEqual(m.CustomLink.objects.count(), 1)

    def test_rows_are_inserted_in_hash_order(self):
        with mock.patch.object(m.LinkPreview.objects, 'bulk_create') as create:
            lp.ensure_rows([f'https://s{i}.example/' for i in range(8)])
        hashes = [r.url_hash for r in create.call_args.args[0]]
        self.assertEqual(hashes, sorted(hashes))


class Unreferenced(Base):
    def test_due_rows_skips_them(self):
        kept = self.row('https://kept.example/')
        self.row('https://orphan.example/', referenced=False)
        self.assertEqual(lp.due_rows(10), [kept])
        self.assertEqual(lp.due_rows(1), [kept])

    def test_purged_after_a_day(self):
        now = timezone.now()
        self.row('https://old.example/', referenced=False, last_seen_at=now - datetime.timedelta(hours=25))
        self.row('https://new.example/', referenced=False, last_seen_at=now - datetime.timedelta(hours=2))
        self.assertEqual(lp.purge_unused(now), 1)


class PreviewDecode(SimpleTestCase):
    def test_pixel_cap_is_about_six_megapixels(self):
        buf = io.BytesIO()
        Image.new('L', (3000, 2100)).save(buf, 'PNG')
        with self.assertRaises(ValidationError):
            images.make_preview_thumbnail(buf.getvalue())

    def test_rotated_photo_is_600_wide_after_orientation(self):
        buf = io.BytesIO()
        exif = Image.Exif()
        exif[274] = 6   # stored 2000x1000, shown 1000x2000
        Image.new('RGB', (2000, 1000)).save(buf, 'JPEG', exif=exif)
        out = images.make_preview_thumbnail(buf.getvalue())
        self.assertEqual(Image.open(out).size, (600, 1200))

    def test_one_decode_at_a_time(self):
        active, peak = [0], [0]
        real = images._open_verified

        def slow(*args, **kwargs):
            active[0] += 1
            peak[0] = max(peak[0], active[0])
            time.sleep(0.05)
            try:
                return real(*args, **kwargs)
            finally:
                active[0] -= 1
        data = make_image('PNG')
        with mock.patch.object(images, '_open_verified', slow):
            threads = [threading.Thread(target=images.make_preview_thumbnail, args=(data,)) for _ in range(3)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(peak[0], 1)


@override_settings(LINK_PREVIEW_BACKGROUND=True, LINK_PREVIEW_MAINTENANCE=True)
class Maintenance(Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, lp, '_next_maintenance', 0.0)
        lp._next_maintenance = 0.0

    def test_at_most_once_per_hour_across_processes(self):
        with mock.patch.object(lp, '_submit_call', return_value=True) as submit:
            self.assertTrue(lp.maybe_maintain())
            self.assertFalse(lp.maybe_maintain())
            lp._next_maintenance = 0.0          # another process: the shared cache still says no
            self.assertFalse(lp.maybe_maintain())
        self.assertEqual(submit.call_count, 1)

    def test_runs_after_a_request(self):
        with mock.patch.object(lp, '_submit_call') as submit:
            request_finished.send(sender=self.__class__)
        submit.assert_called_once_with(lp._run_maintenance)

    def test_off_when_disabled_and_never_raises(self):
        with override_settings(LINK_PREVIEW_MAINTENANCE=False), mock.patch.object(lp, '_submit_call') as submit:
            self.assertFalse(lp.maybe_maintain())
        submit.assert_not_called()
        with mock.patch.object(lp.cache, 'add', side_effect=RuntimeError('db')):
            self.assertFalse(lp.maybe_maintain())

    def test_job_purges_and_refreshes_due_rows(self):
        self.row('https://stale.example/', status='ok',
                 next_refresh_at=timezone.now() - datetime.timedelta(days=1))
        self.row('https://orphan.example/', referenced=False,
                 last_seen_at=timezone.now() - datetime.timedelta(days=2))
        with mock.patch.object(lf, 'fetch_preview', return_value=self.good(image_data=None)) as fetch, \
                mock.patch.object(lp.connection, 'close'):
            lp._run_maintenance()
        fetch.assert_called_once_with('https://stale.example/')
        self.assertEqual(m.LinkPreview.objects.count(), 1)

    def test_background_job_releases_its_connection_before_fetching(self):
        row = self.row()
        order = []
        fake = mock.Mock(in_atomic_block=False)
        fake.close.side_effect = lambda: order.append('close')
        with mock.patch.object(lp, 'connection', fake), \
                mock.patch.object(lf, 'fetch_preview',
                                  side_effect=lambda url: order.append('fetch') or lf.PreviewResult('failed')):
            lp.refresh_row(row, release_connection=True)
        self.assertEqual(order[:2], ['close', 'fetch'])
