import os
import tempfile
from unittest import mock

from django.core.cache import cache
from django.core.files.storage import default_storage
from django.test import SimpleTestCase, TestCase, override_settings

from portman import self_keepalive as k

RENDER = {'RENDER': 'true', 'RENDER_EXTERNAL_URL': 'https://app.onrender.com'}


@override_settings(DEBUG=False, TESTING=False, KEEPALIVE_SELF=True, SITE_URL='http://localhost:8000')
class Enabled(SimpleTestCase):
    def target(self, env):
        with mock.patch.dict(os.environ, env, clear=True):
            return k.target_url()

    def test_on_render(self):
        self.assertEqual(self.target(RENDER), 'https://app.onrender.com/healthz')

    def test_never_outside_render(self):
        self.assertIsNone(self.target({'RENDER_EXTERNAL_URL': 'https://app.onrender.com'}))

    def test_never_in_tests_debug_or_when_switched_off(self):
        for setting in ({'TESTING': True}, {'DEBUG': True}, {'KEEPALIVE_SELF': False}):
            with override_settings(**setting):
                self.assertIsNone(self.target(RENDER), setting)

    def test_only_a_public_https_address(self):
        self.assertIsNone(self.target({'RENDER': 'true'}))

    def test_start_does_nothing_when_disabled(self):
        with mock.patch('threading.Thread') as thread, mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(k.start())
        thread.assert_not_called()

    def test_start_runs_one_daemon_thread(self):
        with mock.patch('threading.Thread') as thread, mock.patch.dict(os.environ, RENDER, clear=True):
            self.assertTrue(k.start())
        self.assertTrue(thread.call_args.kwargs['daemon'])


class Timer(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.lock = os.path.join(folder.name, 'lock')

    def test_only_one_worker_holds_the_lock(self):
        first, second = k.Timer('u', self.lock), k.Timer('u', self.lock)
        self.assertTrue(first.is_leader())
        self.assertTrue(first.is_leader())
        self.assertFalse(second.is_leader())
        first.release()   # the worker exits: another one takes over
        self.assertTrue(second.is_leader())
        second.release()

    def test_database_task_every_eight_hours(self):
        timer = k.Timer('u', self.lock)
        with mock.patch.object(k, 'ping') as ping, mock.patch.object(k, 'database_task') as task:
            for now in (1000, 1600, 1000 + k.DATABASE_EVERY - 1, 1000 + k.DATABASE_EVERY):
                timer.tick(now)
        self.assertEqual(ping.call_count, 4)
        self.assertEqual(task.call_count, 2)
        timer.release()

    def test_failures_do_not_escape_and_the_database_is_retried(self):
        timer = k.Timer('u', self.lock)
        with mock.patch.object(k, 'ping', side_effect=OSError), \
                mock.patch.object(k, 'database_task', side_effect=[RuntimeError, None]) as task, \
                self.assertLogs('portman.self_keepalive', 'WARNING'):
            timer.tick(1000)
            timer.tick(1600)
        self.assertEqual(task.call_count, 2)
        timer.release()

    def test_restarts_do_not_repeat_the_database_task(self):
        cache.clear()
        with mock.patch.object(k.connections, 'close_all'), \
                mock.patch('portman.views_keepalive.touch_database') as touch:
            for _boot in range(20):   # a new process each time: only the shared cache remembers
                timer = k.Timer('u', self.lock)
                with mock.patch.object(k, 'ping'):
                    timer.tick(1000)
                timer.release()
        self.assertEqual(touch.call_count, 1)

    def test_the_ping_makes_no_database_or_storage_request(self):
        with self.assertNumQueries(0), \
                mock.patch.object(default_storage, '_wrapped', new=mock.NonCallableMock(spec=[])), \
                mock.patch('portman.services.link_previews.maybe_maintain') as maintain:
            response = self.client.get('/healthz')   # exactly what the timer requests
        self.assertEqual(response.status_code, 200)
        maintain.assert_not_called()

    def test_the_timer_requests_only_healthz(self):
        with mock.patch.dict(os.environ, RENDER, clear=True), \
                override_settings(TESTING=False, DEBUG=False, KEEPALIVE_SELF=True):
            url = k.target_url()
        self.assertTrue(url.endswith('/healthz'))


class Uptime(SimpleTestCase):
    def test_healthz_says_how_long_the_process_has_run(self):
        response = self.client.get('/healthz')
        self.assertEqual(response.content, b'ok')
        self.assertGreaterEqual(int(response['X-Uptime-Seconds']), 0)
