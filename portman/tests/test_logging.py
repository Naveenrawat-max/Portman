import logging

from django.conf import settings
from django.test import TestCase, override_settings


class LoggingConfigTests(TestCase):
    def test_config_shape(self):
        cfg = settings.LOGGING
        self.assertIn('console', cfg['handlers'])
        self.assertEqual(cfg['loggers']['portman']['level'], 'INFO')
        self.assertEqual(cfg['loggers']['django.request']['level'], 'ERROR')
        self.assertIn('console', cfg['loggers']['django.request']['handlers'])
        self.assertFalse(cfg['disable_existing_loggers'])

    def test_server_error_logs_traceback(self):
        from django.http import HttpResponse
        from django.test import Client
        from django.urls import path

        def broken(request):
            raise RuntimeError('boom')
        urls = type('U', (), {'urlpatterns': [path('boom/', broken)]})
        client = Client(raise_request_exception=False)
        with override_settings(ROOT_URLCONF=urls, DEBUG=False), \
                self.assertLogs('django.request', level='ERROR') as logs:
            resp = client.get('/boom/')
        self.assertEqual(resp.status_code, 500)
        self.assertTrue(any(r.exc_info for r in logs.records))

    def test_portman_info_is_emitted(self):
        with self.assertLogs('portman.services.ratelimit', level='INFO'):
            logging.getLogger('portman.services.ratelimit').info('hello')
