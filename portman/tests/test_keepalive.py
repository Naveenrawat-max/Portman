"""/healthz and /tasks/keepalive: the two URLs an outside scheduler calls to keep free plans awake."""
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import OperationalError
from django.test import TestCase, override_settings
from django.utils import timezone

from portman.validators import validate_username

TOKEN = 'k' * 32
MAINTAIN = 'portman.services.link_previews.maybe_maintain'


class HealthzTests(TestCase):
    def test_get_and_head_answer_ok_without_any_query_or_cookie(self):
        for method in (self.client.get, self.client.head):
            with self.assertNumQueries(0):
                response = method('/healthz')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'text/plain; charset=utf-8')
            self.assertEqual(response['Cache-Control'], 'no-store')
            self.assertFalse(response.cookies)
        self.assertEqual(self.client.get('/healthz').content, b'ok')

    def test_a_session_cookie_is_ignored(self):
        self.client.cookies['user_session'] = 'x' * 32
        with self.assertNumQueries(0):
            self.assertEqual(self.client.get('/healthz').status_code, 200)

    @override_settings(SECURE_SSL_REDIRECT=True, ALLOWED_HOSTS=['example.com'])
    def test_no_redirect_and_no_host_check(self):
        self.assertEqual(self.client.get('/healthz', HTTP_HOST='10.0.0.7:10000').status_code, 200)

    def test_other_methods_are_refused_without_a_query(self):
        with self.assertNumQueries(0):
            self.assertEqual(self.client.post('/healthz').status_code, 405)

    def test_health_requests_skip_link_preview_maintenance(self):
        with mock.patch(MAINTAIN) as maintain:
            self.client.get('/healthz')
            maintain.assert_not_called()
            self.client.get('/robots.txt')   # the skip does not leak into the next request
            maintain.assert_called_once()


@override_settings(CRON_TOKEN=TOKEN)
class KeepaliveTests(TestCase):
    URL = '/tasks/keepalive'

    def setUp(self):
        cache.clear()

    def call(self, method='get', token=TOKEN, client=None):
        headers = {'HTTP_AUTHORIZATION': f'Bearer {token}'} if token is not None else {}
        return getattr(client or self.client, method)(self.URL, **headers)

    def expired_session(self):
        return Session.objects.create(session_key='old', session_data='',
                                      expire_date=timezone.now() - timedelta(days=1))

    def test_get_and_post_answer_a_tiny_text_without_cookies(self):
        client = self.client_class(enforce_csrf_checks=True)
        for method in ('get', 'post'):
            response = self.call(method, client=client)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, b'ok')
            self.assertEqual(response['Cache-Control'], 'no-store')
            self.assertFalse(response.cookies)

    def test_queries_a_real_table(self):
        self.call()   # the cleanups are done, so only the activity query and the cache remain
        with self.assertNumQueries(1) as queries:   # tests use the in-memory cache
            self.call()
        sql = queries.captured_queries[0]['sql']
        self.assertIn('portman_profile', sql)
        self.assertIn('LIMIT 1', sql)

    def test_wrong_or_missing_token_is_404_and_does_nothing(self):
        self.expired_session()
        for token in (None, '', 'wrong' * 8, TOKEN + 'x', 'é' * 32):
            with self.assertNumQueries(0):
                self.assertEqual(self.call(token=token).status_code, 404, token)
        with self.assertNumQueries(0):
            self.assertEqual(self.client.get(self.URL, {'token': TOKEN}).status_code, 404)
        self.assertEqual(Session.objects.count(), 1)

    def test_unset_or_short_token_turns_it_off(self):
        for configured in ('', 'short-token'):
            with override_settings(CRON_TOKEN=configured):
                self.assertEqual(self.call(token=configured).status_code, 404)

    def test_other_methods_are_refused(self):
        self.assertEqual(self.call('delete').status_code, 405)

    def test_database_failure_is_503(self):
        with mock.patch('portman.views_keepalive.touch_database', side_effect=OperationalError('down')), \
                self.assertLogs('portman', 'ERROR'), self.assertLogs('django.request', 'ERROR'):
            self.assertEqual(self.call().status_code, 503)

    def test_cleanups_run_at_most_once_in_20_hours(self):
        with mock.patch('portman.views_keepalive.call_command') as command:
            self.call()
            self.call()
        self.assertEqual([c.args[0] for c in command.call_args_list],
                         ['purge_view_hashes', 'clearsessions', 'purge_cache', 'retry_deletions'])

    def test_cleanups_really_run(self):
        self.expired_session()
        self.assertEqual(self.call().status_code, 200)
        self.assertEqual(Session.objects.count(), 0)

    def test_a_failed_cleanup_is_reported_and_retried(self):
        def fail_sessions(name, **kwargs):
            if name == 'clearsessions':
                raise RuntimeError('boom')

        with mock.patch('portman.views_keepalive.call_command', side_effect=fail_sessions) as command, \
                self.assertLogs('portman', 'ERROR'), self.assertLogs('django.request', 'ERROR'):
            response = self.call()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(command.call_count, 4)   # one failure does not stop the others
        with mock.patch('portman.views_keepalive.call_command') as command:
            self.assertEqual(self.call().status_code, 200)
        self.assertEqual(command.call_count, 4)

    def test_a_cache_that_cannot_be_written_is_not_reported_as_ok(self):
        # DatabaseCache swallows write errors and returns False from add().
        with mock.patch('portman.views_keepalive.cache.add', return_value=False), \
                self.assertLogs('django.request', 'ERROR'):
            self.assertEqual(self.call().status_code, 503)


    def test_works_with_the_database_cache_used_in_production(self):
        caches = {'default': {'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
                              'LOCATION': 'keepalive_test_cache'}}
        with override_settings(CACHES=caches):
            call_command('createcachetable', stdout=StringIO())
            self.expired_session()
            self.assertEqual(self.call().status_code, 200)
            self.assertEqual(Session.objects.count(), 0)
            self.expired_session()
            self.assertEqual(self.call().status_code, 200)
            self.assertEqual(Session.objects.count(), 1)   # not again within 20 hours


class ReservedNameTests(TestCase):
    def test_the_new_paths_cannot_be_usernames(self):
        for name in ('healthz', 'tasks'):
            with self.assertRaises(ValidationError):
                validate_username(name)
