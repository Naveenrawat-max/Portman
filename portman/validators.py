"""Plain validators shared by models and forms."""
import re

from django.core.exceptions import ValidationError

USERNAME_RE = re.compile(r'^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$')
USERNAME_MIN, USERNAME_MAX = 3, 30

RESERVED_USERNAMES = frozenset({
    'admin', 'login', 'logout', 'register', 'api', 'settings', 'dashboard',
    'static', 'media', 'user', 'users', 'about', 'privacy', 'terms', 'help',
    'support', 'portman', 'www', 'report', 'verify', 'password', 'robots',
    'sitemap', 'favicon',
})


def validate_username(value):
    """3-30 chars of lowercase a-z, 0-9 and hyphen; no edge hyphens; not reserved."""
    if not (USERNAME_MIN <= len(value) <= USERNAME_MAX):
        raise ValidationError(
            f'Username must be {USERNAME_MIN}-{USERNAME_MAX} characters.', code='username_length')
    if not USERNAME_RE.match(value):
        raise ValidationError(
            'Use only lowercase letters, numbers and hyphens (no hyphen at the start or end).',
            code='username_chars')
    if value in RESERVED_USERNAMES:
        raise ValidationError('This username is reserved.', code='username_reserved')
