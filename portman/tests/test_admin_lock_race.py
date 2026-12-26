"""An admin hide that lands while the owner is saving must survive."""
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from portman import views_dashboard
from portman.models import Profile
from portman.services import moderation

from .helpers import PASSWORD as PW


class AdminLockRaceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('jane-doe', 'j@example.com', PW)
        Profile.objects.filter(user=self.user).update(visibility='open')
        self.client.force_login(self.user)

    def admin_hides_meanwhile(self):
        moderation.hide_profile(Profile.objects.get(user=self.user))

    def test_profile_form_save_does_not_undo_admin_lock(self):
        real_valid = views_dashboard.ProfileEditForm.is_valid

        def valid_then_admin_acts(form):
            result = real_valid(form)
            self.admin_hides_meanwhile()   # lands after the page loaded its copy
            return result
        with mock.patch.object(views_dashboard.ProfileEditForm, 'is_valid', valid_then_admin_acts):
            resp = self.client.post(reverse('edit_profile'), {
                'full_name': 'Jane Doe', 'headline': 'New headline', 'remote_preference': 'any',
                'salary_currency': 'USD'})
        self.assertEqual(resp.status_code, 302)
        profile = Profile.objects.get(user=self.user)
        self.assertTrue(profile.locked_by_admin)
        self.assertEqual(profile.visibility, 'hidden')
        self.assertEqual(profile.headline, 'New headline')   # the owner's edit still lands

    def test_profile_form_save_does_not_undo_username_change(self):
        real_valid = views_dashboard.ProfileEditForm.is_valid

        def valid_then_rename(form):
            result = real_valid(form)
            Profile.objects.filter(user=self.user).update(username='renamed-elsewhere')
            return result
        with mock.patch.object(views_dashboard.ProfileEditForm, 'is_valid', valid_then_rename):
            self.client.post(reverse('edit_profile'), {
                'full_name': 'Jane', 'headline': 'x', 'remote_preference': 'any',
                'salary_currency': 'USD'})
        self.assertEqual(Profile.objects.get(user=self.user).username, 'renamed-elsewhere')

    def test_opening_a_profile_rechecks_the_lock(self):
        Profile.objects.filter(user=self.user).update(visibility='hidden')
        real = views_dashboard._profile

        def stale_profile(request):
            profile = real(request)          # loaded before the admin acts
            self.admin_hides_meanwhile()
            return profile
        with mock.patch.object(views_dashboard, '_profile', stale_profile):
            resp = self.client.post(reverse('set_visibility'), {'visibility': 'open'})
        self.assertEqual(resp.status_code, 302)
        profile = Profile.objects.get(user=self.user)
        self.assertEqual(profile.visibility, 'hidden')
        self.assertTrue(profile.locked_by_admin)
