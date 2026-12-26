from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from portman.validators import RESERVED_USERNAMES, validate_username


class UsernameValidatorTests(SimpleTestCase):
    def test_accepts_valid(self):
        for name in ['abc', 'a1b', 'john-doe', 'x' * 30, 'a-b-c']:
            validate_username(name)

    def test_rejects_bad_length(self):
        for name in ['', 'ab', 'x' * 31]:
            with self.assertRaises(ValidationError):
                validate_username(name)

    def test_rejects_bad_characters(self):
        for name in ['John', 'a_b', 'a b', 'a.b', 'ab@c', 'üser1', '-abc', 'abc-']:
            with self.assertRaises(ValidationError, msg=name):
                validate_username(name)

    def test_rejects_reserved_words(self):
        expected = {
            'admin', 'login', 'logout', 'register', 'api', 'settings', 'dashboard',
            'static', 'media', 'user', 'users', 'about', 'privacy', 'terms', 'help',
            'support', 'portman', 'www', 'report',
        }
        self.assertTrue(expected <= set(RESERVED_USERNAMES))
        for name in expected:
            with self.assertRaises(ValidationError, msg=name):
                validate_username(name)
