from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from portman.models import Profile

from .helpers import PASSWORD as PW


class AdminUserTests(TestCase):
    def setUp(self):
        self.su = User.objects.create_superuser('boss', 'boss@example.com', PW)
        self.client.force_login(self.su)

    def test_add_user_page_has_no_profile_inline(self):
        resp = self.client.get(reverse('admin:auth_user_add'))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'id_profile-0-username')

    def test_adding_a_user_does_not_500(self):
        resp = self.client.post(reverse('admin:auth_user_add'), {
            'username': 'fresh-user', 'password1': PW, 'password2': PW})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(Profile.objects.filter(user__username='fresh-user').exists())

    def test_change_page_still_shows_profile_inline(self):
        resp = self.client.get(reverse('admin:auth_user_change', args=[self.su.pk]))
        self.assertContains(resp, 'profile-0-username')

    def test_duplicate_email_on_change_is_a_form_error(self):
        other = User.objects.create_user('someone', 'taken@example.com', PW)
        resp = self.client.post(reverse('admin:auth_user_change', args=[self.su.pk]), {
            'username': 'boss', 'email': 'TAKEN@example.com', 'is_active': 'on', 'is_staff': 'on',
            'is_superuser': 'on', 'date_joined_0': '2020-01-01', 'date_joined_1': '00:00:00',
            'profile-TOTAL_FORMS': '1', 'profile-INITIAL_FORMS': '1', 'profile-MIN_NUM_FORMS': '0',
            'profile-MAX_NUM_FORMS': '1', 'profile-0-id': self.su.profile.pk,
            'profile-0-user': self.su.pk, 'profile-0-username': self.su.profile.username,
            'profile-0-visibility': 'hidden', 'profile-0-remote_preference': 'any',
            'profile-0-salary_currency': 'USD',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'already uses this email')
        self.su.refresh_from_db()
        self.assertEqual(self.su.email, 'boss@example.com')
        self.assertTrue(other.pk)
