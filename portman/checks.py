"""Deploy-time checks (run with `manage.py check --deploy`)."""
from urllib.parse import urlparse

from django.conf import settings
from django.core.checks import Error, Tags, register

LOCAL_HOSTS = {'localhost', '127.0.0.1', '::1', '0.0.0.0'}


@register(Tags.security, deploy=True)
def production_config_check(app_configs, **kwargs):
    if settings.DEBUG:
        return []
    errors = []
    host = (urlparse(settings.SITE_URL).hostname or '').lower()
    if not host or host in LOCAL_HOSTS or host.endswith('.local'):
        errors.append(Error(
            'SITE_URL points at localhost, so verification and reset links in emails would be broken.',
            hint='Set the SITE_URL environment variable to the public https URL of the site.',
            id='portman.E001'))
    email_host = (getattr(settings, 'EMAIL_HOST', '') or '').lower()
    if 'console' in settings.EMAIL_BACKEND or email_host in ('', 'localhost'):
        errors.append(Error(
            'EMAIL_HOST is not set, so emails are only printed to the logs and nobody can verify an account.',
            hint='Set EMAIL_HOST (and EMAIL_HOST_USER / EMAIL_HOST_PASSWORD) for a real SMTP server.',
            id='portman.E002'))
    return errors
