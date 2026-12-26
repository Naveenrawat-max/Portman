import datetime

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from portman.models import ShareLink
from portman.services import sharing

from .helpers import PASSWORD as PW


class ExpiryChoiceTests(SimpleTestCase):
    now = datetime.datetime(2027, 1, 1, 12, 0, tzinfo=datetime.timezone.utc)

    def test_presets(self):
        self.assertEqual(sharing.expiry_from_choice('24h', None, self.now), self.now + datetime.timedelta(hours=24))
        self.assertEqual(sharing.expiry_from_choice('7d', None, self.now), self.now + datetime.timedelta(days=7))
        self.assertEqual(sharing.expiry_from_choice('30d', None, self.now), self.now + datetime.timedelta(days=30))

    def test_never_is_none(self):
        self.assertIsNone(sharing.expiry_from_choice('never', None, self.now))

    def test_custom_date_is_end_of_that_day(self):
        got = sharing.expiry_from_choice('custom', datetime.date(2027, 2, 1), self.now)
        self.assertEqual((got.year, got.month, got.day, got.hour), (2027, 2, 1, 23))

    def test_custom_requires_future_date(self):
        with self.assertRaises(ValueError):
            sharing.expiry_from_choice('custom', datetime.date(2026, 12, 31), self.now)
        with self.assertRaises(ValueError):
            sharing.expiry_from_choice('custom', None, self.now)

    def test_unknown_choice(self):
        with self.assertRaises(ValueError):
            sharing.expiry_from_choice('forever', None, self.now)


class MatchKeyTests(TestCase):
    def setUp(self):
        self.profile = User.objects.create_user('amy-lee', 'a@example.com', PW).profile
        self.link = sharing.create_link(self.profile, None)

    def test_keys_are_random_and_long(self):
        other = sharing.create_link(self.profile, None)
        self.assertNotEqual(self.link.key, other.key)
        self.assertGreaterEqual(len(self.link.key), 32)

    def test_match(self):
        self.assertEqual(sharing.match_key(self.profile, self.link.key), self.link)

    def test_wrong_and_empty(self):
        self.assertIsNone(sharing.match_key(self.profile, 'nope'))
        self.assertIsNone(sharing.match_key(self.profile, ''))
        self.assertIsNone(sharing.match_key(self.profile, 'ü' * 40))

    def test_other_profiles_key_does_not_match(self):
        other = User.objects.create_user('bob-ray', 'b@example.com', PW).profile
        self.assertIsNone(sharing.match_key(other, self.link.key))

    def test_is_usable(self):
        now = timezone.now()
        self.assertTrue(self.link.is_usable(now))
        self.link.expires_at = now - datetime.timedelta(seconds=1)
        self.assertFalse(self.link.is_usable(now))
        self.link.expires_at = now + datetime.timedelta(hours=1)
        self.assertTrue(self.link.is_usable(now))
        self.link.active = False
        self.assertFalse(self.link.is_usable(now))

    def test_match_uses_constant_time_compare(self):
        from unittest import mock
        with mock.patch('portman.services.sharing.hmac.compare_digest', return_value=False) as cd:
            sharing.match_key(self.profile, 'x')
        self.assertTrue(cd.called)
