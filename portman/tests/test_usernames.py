from django.contrib.auth.models import User
from django.test import TestCase

from portman.services.usernames import suggest_username

from .helpers import PASSWORD as PW


class SuggestUsernameTests(TestCase):
    def test_sanitizes(self):
        self.assertEqual(suggest_username('John_Doe!'), 'john-doe')

    def test_pads_short_and_avoids_reserved(self):
        self.assertTrue(len(suggest_username('a')) >= 3)
        self.assertNotEqual(suggest_username('admin'), 'admin')

    def test_unique_against_existing_profiles(self):
        User.objects.create_user('taken', password=PW)
        self.assertEqual(suggest_username('taken'), 'taken-2')

    def test_truncates(self):
        self.assertLessEqual(len(suggest_username('x' * 50)), 30)
