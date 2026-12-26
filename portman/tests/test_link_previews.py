"""Link-preview cache: normalisation, one-query reads, refresh, backoff, queueing, purge, command."""
import datetime
import io
import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from portman import models as m
from portman.services import images, link_fetch, link_previews as lp
from portman.tests.helpers import PASSWORD as PW
from portman.tests.test_images import make_image

MEDIA = tempfile.mkdtemp()


class Normalise(SimpleTestCase):
    def test_equivalent_urls_share_a_hash(self):
        a = lp.url_hash(lp.normalize_url('HTTP://Example.COM:80/a#top'))
        b = lp.url_hash(lp.normalize_url('http://example.com/a'))
        self.assertEqual(a, b)
        self.assertEqual(len(a), 64)
        self.assertEqual(lp.normalize_url('https://example.com'), 'https://example.com/')
        self.assertNotEqual(lp.normalize_url('http://example.com/a?x=1'), lp.normalize_url('http://example.com/a?x=2'))

    def test_unusable_urls_are_none(self):
        for bad in (None, '', '  ', 'javascript:alert(1)', 'ftp://example.com/', 'not a url', 'http:///x',
                    'http://example.com/' + 'a' * 2100):
            self.assertIsNone(lp.normalize_url(bad), bad)


class PreviewBase(TestCase):
    def setUp(self):
        cache.clear()   # the per-user new-URL limit
        self.user = User.objects.create_user('jane-doe', 'jane@example.com', PW)
        self.profile = self.user.profile

    def row(self, url='https://example.com/', **kwargs):
        return m.LinkPreview.objects.create(url=url, url_hash=lp.url_hash(lp.normalize_url(url)), **kwargs)


class PreviewsFor(PreviewBase):
    def test_single_query_and_maps_raw_urls(self):
        self.row('https://a.example/', status='ok', title='A')
        self.row('https://b.example/x', status='ok', title='B')
        urls = ['https://a.example/#frag', 'https://B.example/x', 'https://missing.example/', 'bad', None, '']
        with CaptureQueriesContext(connection) as ctx:
            found = lp.previews_for(urls)
        self.assertEqual(len(ctx), 1)
        self.assertEqual(found['https://a.example/#frag'].title, 'A')
        self.assertEqual(found['https://B.example/x'].title, 'B')
        self.assertNotIn('https://missing.example/', found)
        self.assertEqual(lp.previews_for([]), {})

    def test_no_query_when_nothing_to_look_up(self):
        with self.assertNumQueries(0):
            lp.previews_for([None, '', 'junk'])


class EnsureRows(PreviewBase):
    def test_creates_pending_rows_once(self):
        hashes = lp.ensure_rows(['https://a.example/', 'https://a.example/#x', 'https://b.example/', 'nope'])
        self.assertEqual(len(hashes), 2)
        self.assertEqual(m.LinkPreview.objects.filter(status='pending').count(), 2)
        self.assertEqual(lp.ensure_rows(['https://a.example/']), [lp.url_hash('https://a.example/')])
        self.assertEqual(m.LinkPreview.objects.count(), 2)

    def test_ok_rows_are_not_refetched_but_touched(self):
        old = timezone.now() - datetime.timedelta(days=10)
        self.row('https://a.example/', status='ok', last_seen_at=old)
        self.assertEqual(lp.ensure_rows(['https://a.example/']), [])
        self.assertGreater(m.LinkPreview.objects.get().last_seen_at, old)


@override_settings(MEDIA_ROOT=MEDIA)
class RefreshRow(PreviewBase):
    def result(self, **kw):
        base = dict(status='ok', final_url='https://example.com/final', title='T', description='D',
                    site_name='S', image_data=None)
        base.update(kw)
        return link_fetch.PreviewResult(**base)

    def refresh(self, row, result):
        m.LinkPreview.objects.filter(pk=row.pk).update(next_refresh_at=None)   # make it due again
        with mock.patch.object(link_fetch, 'fetch_preview', return_value=result):
            lp.refresh_row(row)
        return m.LinkPreview.objects.get(pk=row.pk)

    def test_success_stores_metadata_and_schedules_next_refresh(self):
        row = self.refresh(self.row(), self.result())
        self.assertEqual((row.status, row.title, row.description, row.site_name), ('ok', 'T', 'D', 'S'))
        self.assertEqual(row.final_url, 'https://example.com/final')
        self.assertEqual(row.fail_count, 0)
        self.assertAlmostEqual((row.next_refresh_at - row.fetched_at).days, 14, delta=0)

    def test_image_is_reencoded_to_small_local_thumbnail(self):
        data = make_image('PNG', size=(2000, 1000))
        row = self.refresh(self.row(), self.result(image_data=data))
        self.assertTrue(row.image.name.startswith('previews/'))
        self.assertTrue(row.image.name.endswith('.webp'))
        with row.image.open('rb') as fh:
            from PIL import Image
            img = Image.open(fh)
            self.assertEqual(img.format, 'WEBP')
            self.assertLessEqual(img.width, 600)
        self.assertNotIn('example', row.image.name)

    def test_bad_image_bytes_keep_the_card_without_image(self):
        row = self.refresh(self.row(), self.result(image_data=b'not an image'))
        self.assertEqual(row.status, 'ok')
        self.assertFalse(row.image)

    def test_failure_backoff_schedule(self):
        row = self.row()
        expected = [1, 6, 24, 24 * 7, 24 * 7]
        for hours in expected:
            row = self.refresh(row, link_fetch.PreviewResult('failed', error='x'))
            self.assertEqual(row.status, 'failed')
            delta = (row.next_refresh_at - row.fetched_at).total_seconds() / 3600
            self.assertAlmostEqual(delta, hours, delta=0.01)
        self.assertEqual(row.fail_count, 5)

    def test_blocked_result_is_recorded(self):
        row = self.refresh(self.row(), link_fetch.PreviewResult('blocked', error='refused'))
        self.assertEqual(row.status, 'blocked')
        self.assertEqual(row.fail_count, 1)

    def test_transient_failure_keeps_earlier_good_data(self):
        row = self.refresh(self.row(), self.result())
        row = self.refresh(row, link_fetch.PreviewResult('failed'))
        self.assertEqual((row.status, row.title, row.fail_count), ('ok', 'T', 1))

    def test_recovery_resets_failures_and_replaces_image(self):
        row = self.refresh(self.row(), self.result(image_data=make_image('PNG')))
        first = row.image.name
        row = self.refresh(row, link_fetch.PreviewResult('failed'))
        with self.captureOnCommitCallbacks(execute=True):
            row = self.refresh(row, self.result(title='New', image_data=None))
        self.assertEqual((row.title, row.fail_count), ('New', 0))
        self.assertFalse(row.image)
        self.assertFalse(row.image.storage.exists(first))

    def test_never_raises(self):
        row = self.row()
        with mock.patch.object(link_fetch, 'fetch_preview', side_effect=RuntimeError('boom')):
            lp.refresh_row(row)
        row.refresh_from_db()
        self.assertEqual((row.status, row.fail_count), ('failed', 1))


class Thumbnail(SimpleTestCase):
    def test_gif_accepted_and_svg_rejected(self):
        self.assertTrue(images.make_preview_thumbnail(make_image('GIF')).name.endswith('.webp'))
        with self.assertRaises(ValidationError):
            images.make_preview_thumbnail(b'<svg xmlns="http://www.w3.org/2000/svg"/>')

    def test_pixel_cap(self):
        from PIL import Image
        buf = io.BytesIO()
        Image.new('1', (6000, 6000)).save(buf, 'PNG')
        with self.assertRaises(ValidationError):
            images.make_preview_thumbnail(buf.getvalue())


@override_settings(LINK_PREVIEW_BACKGROUND=True)
class Queueing(PreviewBase):
    def test_saving_urls_creates_pending_rows_and_queues_on_commit(self):
        with mock.patch.object(lp, '_submit') as submit:
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                m.Project.objects.create(profile=self.profile, title='P', description='d',
                                         start_date=datetime.date(2024, 1, 1),
                                         live_url='https://live.example/', repository_url='https://git.example/r')
            self.assertEqual(m.LinkPreview.objects.filter(status='pending').count(), 2)
            submit.assert_not_called()          # nothing before the commit
            for cb in callbacks:
                cb()
        self.assertEqual(submit.call_count, 2)

    def test_every_url_model_queues(self):
        with mock.patch.object(lp, '_submit') as submit, self.captureOnCommitCallbacks(execute=True):
            self.profile.website = 'https://me.example/'
            self.profile.save()
            m.CustomLink.objects.create(profile=self.profile, label='x', url='https://l.example/')
            m.Certification.objects.create(profile=self.profile, title='c', organization='o',
                                           issue_date=datetime.date(2024, 1, 1), credential_url='https://c.example/')
            m.Publication.objects.create(profile=self.profile, title='p', publication_date=datetime.date(2024, 1, 1),
                                         link='https://p.example/')
        self.assertEqual(submit.call_count, 4)

    def test_rollback_leaves_no_rows_and_queues_nothing(self):
        with mock.patch.object(lp, '_submit') as submit:
            from django.db import transaction
            with self.captureOnCommitCallbacks(execute=True):
                try:
                    with transaction.atomic():
                        m.CustomLink.objects.create(profile=self.profile, label='x', url='https://l.example/')
                        raise RuntimeError
                except RuntimeError:
                    pass
        self.assertEqual(m.LinkPreview.objects.count(), 0)
        submit.assert_not_called()

    def test_saving_without_urls_or_unrelated_fields_does_nothing(self):
        with CaptureQueriesContext(connection) as ctx:
            self.profile.headline = 'hi'
            self.profile.save(update_fields=['headline'])
        self.assertFalse([q for q in ctx.captured_queries if 'linkpreview' in q['sql'].lower()])

    def test_disabled_in_settings_does_not_submit(self):
        with override_settings(LINK_PREVIEW_BACKGROUND=False), mock.patch.object(lp, '_get_executor') as ex:
            with self.captureOnCommitCallbacks(execute=True):
                m.CustomLink.objects.create(profile=self.profile, label='x', url='https://l.example/')
        ex.assert_not_called()
        self.assertEqual(m.LinkPreview.objects.filter(status='pending').count(), 1)

    def test_full_queue_drops_and_leaves_pending(self):
        row = self.row('https://q.example/')
        slots = mock.Mock()
        slots.acquire.return_value = False
        with mock.patch.object(lp, '_slots', slots), mock.patch.object(lp, '_get_executor') as ex:
            self.assertFalse(lp._submit(row.url_hash))
        ex.assert_not_called()
        row.refresh_from_db()
        self.assertEqual(row.status, 'pending')

    def test_executor_is_small_and_job_refreshes_row(self):
        self.assertEqual(lp._get_executor()._max_workers, 2)
        row = self.row('https://q.example/')
        with mock.patch.object(lp, 'refresh_row') as refresh, mock.patch.object(lp.connection, 'close'):
            lp._run_job(row.url_hash)
        refresh.assert_called_once()
        self.assertEqual(refresh.call_args.args[0].pk, row.pk)

    def test_job_ignores_missing_rows(self):
        with mock.patch.object(lp, 'refresh_row') as refresh, mock.patch.object(lp.connection, 'close'):
            lp._run_job('0' * 64)
        refresh.assert_not_called()


class Requeue(PreviewBase):
    def test_only_own_urls_are_requeued(self):
        other = User.objects.create_user('other-guy', 'o@example.com', PW)
        m.CustomLink.objects.create(profile=self.profile, label='x', url='https://mine.example/')
        m.CustomLink.objects.create(profile=other.profile, label='y', url='https://theirs.example/')
        m.LinkPreview.objects.update(status='failed', fail_count=3, next_refresh_at=timezone.now() + datetime.timedelta(days=7))
        with mock.patch.object(lp, 'enqueue') as enqueue, self.captureOnCommitCallbacks(execute=True):
            count = lp.requeue_for_profile(self.profile)
        self.assertEqual(count, 1)
        self.assertEqual(enqueue.call_args.args[0], [lp.url_hash('https://mine.example/')])
        mine = m.LinkPreview.objects.get(url='https://mine.example/')
        theirs = m.LinkPreview.objects.get(url='https://theirs.example/')
        self.assertEqual((mine.status, mine.fail_count, mine.next_refresh_at), ('pending', 0, None))
        self.assertEqual((theirs.status, theirs.fail_count), ('failed', 3))

    def test_ok_rows_keep_their_card_while_refreshing(self):
        m.CustomLink.objects.create(profile=self.profile, label='x', url='https://mine.example/')
        m.LinkPreview.objects.update(status='ok', title='Keep', next_refresh_at=timezone.now() + datetime.timedelta(days=9))
        with mock.patch.object(lp, 'enqueue'):
            lp.requeue_for_profile(self.profile)
        row = m.LinkPreview.objects.get()
        self.assertEqual((row.status, row.title, row.next_refresh_at), ('ok', 'Keep', None))


class DueAndPurge(PreviewBase):
    def reference(self, *rows):
        m.CustomLink.objects.bulk_create(
            [m.CustomLink(profile=self.profile, label='x', url=r.url) for r in rows])

    def test_due_order_pending_first_then_stale_and_skips_backed_off(self):
        now = timezone.now()
        day = datetime.timedelta(days=1)
        stale = self.row('https://stale.example/', status='ok', next_refresh_at=now - day)
        fresh = self.row('https://fresh.example/', status='ok', next_refresh_at=now + day)
        pending = self.row('https://pending.example/')
        retry = self.row('https://retry.example/', status='failed', next_refresh_at=now - day)
        backoff = self.row('https://backoff.example/', status='failed', next_refresh_at=now + day)
        self.reference(stale, fresh, pending, retry, backoff)
        due = list(lp.due_rows(10, now))
        self.assertEqual(due[0], pending)
        self.assertCountEqual(due[1:], [stale, retry])
        self.assertNotIn(fresh, due)
        self.assertNotIn(backoff, due)
        self.assertEqual(len(lp.due_rows(1, now)), 1)

    @override_settings(MEDIA_ROOT=MEDIA)
    def test_purge_deletes_unreferenced_old_rows_and_their_files(self):
        m.CustomLink.objects.create(profile=self.profile, label='x', url='https://used.example/')
        now = timezone.now()
        old = now - datetime.timedelta(days=31)
        used = m.LinkPreview.objects.get(url='https://used.example/')
        m.LinkPreview.objects.filter(pk=used.pk).update(last_seen_at=old)
        gone = self.row('https://gone.example/', last_seen_at=old)
        gone.image.save('x.webp', images.make_preview_thumbnail(make_image('PNG')), save=True)
        name, storage = gone.image.name, gone.image.storage
        recent = self.row('https://recent.example/', last_seen_at=now - datetime.timedelta(hours=5))
        with self.captureOnCommitCallbacks(execute=True):
            deleted = lp.purge_unused(now)
        self.assertEqual(deleted, 1)
        self.assertFalse(m.LinkPreview.objects.filter(pk=gone.pk).exists())
        self.assertFalse(storage.exists(name))
        self.assertTrue(m.LinkPreview.objects.filter(pk=used.pk).exists())
        self.assertTrue(m.LinkPreview.objects.filter(pk=recent.pk).exists())
        used.refresh_from_db()
        self.assertGreater(used.last_seen_at, old)


class CommandTests(PreviewBase):
    def reference(self):
        m.CustomLink.objects.bulk_create(
            [m.CustomLink(profile=self.profile, label='x', url=r.url) for r in m.LinkPreview.objects.all()])

    def run_cmd(self, *args):
        out = io.StringIO()
        call_command('refresh_link_previews', *args, stdout=out)
        return out.getvalue()

    def test_refreshes_due_rows_up_to_limit_pending_first(self):
        now = timezone.now()
        for i in range(3):
            self.row(f'https://p{i}.example/')
        stale = self.row('https://stale.example/', status='ok', next_refresh_at=now - datetime.timedelta(days=1))
        self.reference()
        seen = []
        with mock.patch.object(lp, 'refresh_row', side_effect=lambda r: seen.append(r.url)):
            out = self.run_cmd('--limit', '3', '--no-purge')
        self.assertEqual(len(seen), 3)
        self.assertNotIn(stale.url, seen)
        self.assertIn('3', out)

    def test_default_run_also_purges_and_survives_errors(self):
        self.row('https://a.example/')
        self.reference()
        with mock.patch.object(lp, 'refresh_row', side_effect=RuntimeError('x')), \
                mock.patch.object(lp, 'purge_unused', return_value=2) as purge:
            out = self.run_cmd()
        purge.assert_called_once()
        self.assertIn('2', out)

    def test_command_backoff_end_to_end(self):
        row = self.row('https://down.example/')
        self.reference()
        with mock.patch.object(link_fetch, 'fetch_preview', return_value=link_fetch.PreviewResult('failed')):
            self.run_cmd('--no-purge')
            row.refresh_from_db()
            self.assertEqual(row.fail_count, 1)
            self.run_cmd('--no-purge')          # inside the 1 h backoff: not tried again
            row.refresh_from_db()
            self.assertEqual(row.fail_count, 1)
            m.LinkPreview.objects.update(next_refresh_at=timezone.now() - datetime.timedelta(minutes=1))
            self.run_cmd('--no-purge')
            row.refresh_from_db()
            self.assertEqual(row.fail_count, 2)
