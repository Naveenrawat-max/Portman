from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from portman.models import Profile


class PublicPrivacyTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'secret-mail@example.com', 'pw-Str0ng!x')
        self.profile = self.user.profile
        self.profile.phone_number = '+15550001111'
        self.profile.save()

    def open_profile(self):
        Profile.objects.filter(pk=self.profile.pk).update(visibility='open')






    def test_contact_info_cannot_change_email(self):
        self.client.force_login(self.user)
        self.client.post(reverse('edit_contact_info'), {'email': 'evil@example.com', 'phone_number': '123'})
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'secret-mail@example.com')
        self.assertEqual(self.user.profile.phone_number, '123')

    def test_dashboard_requires_login(self):
        resp = self.client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 302)

    def test_superuser_gets_profile_with_username(self):
        su = User.objects.create_superuser('Boss', 'b@example.com', 'pw')
        self.assertTrue(su.profile.username)

    def test_admin_changelists_load(self):
        su = User.objects.create_superuser('boss2', 'b2@example.com', 'pw')
        self.client.force_login(su)
        for name in ('auth_user', 'portman_profile', 'portman_project'):
            self.assertEqual(self.client.get(reverse(f'admin:{name}_changelist')).status_code, 200)
