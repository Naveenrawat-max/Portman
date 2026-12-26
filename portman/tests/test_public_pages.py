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

    def test_home_lists_only_open_profiles_without_email(self):
        resp = self.client.get(reverse('home'))
        self.assertNotContains(resp, 'jane-doe')
        self.open_profile()
        resp = self.client.get(reverse('home'))
        self.assertContains(resp, 'jane-doe')
        self.assertNotContains(resp, 'secret-mail@example.com')

    def test_home_hides_inactive_users(self):
        self.open_profile()
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertNotContains(self.client.get(reverse('home')), 'jane-doe')

    def test_user_details_hidden_profile_404_for_visitor(self):
        resp = self.client.get(reverse('user_details', args=[self.profile.pk]))
        self.assertEqual(resp.status_code, 404)

    def test_user_details_open_has_no_pii(self):
        self.open_profile()
        resp = self.client.get(reverse('user_details', args=[self.profile.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'secret-mail@example.com')
        self.assertNotContains(resp, '+15550001111')

    def test_owner_sees_own_hidden_profile(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse('user_details', args=[self.profile.pk]))
        self.assertEqual(resp.status_code, 200)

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
