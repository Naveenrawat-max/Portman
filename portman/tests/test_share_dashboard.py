import datetime

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from portman.models import ShareLink
from portman.services import sharing

from .helpers import PASSWORD as PW


class ShareDashboardTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'j@example.com', PW)
        self.p = self.user.profile
        self.other = User.objects.create_user('other-guy', 'o@example.com', PW)
        self.client.force_login(self.user)

    def post(self, name, data=None, args=None):
        return self.client.post(reverse(name, args=args or []), data or {})

    # auth
    def test_all_share_views_require_login(self):
        link = sharing.create_link(self.p, None)
        self.client.logout()
        for name, args, method in (('share', [], 'get'), ('share_create', [], 'post'),
                                   ('share_update', [link.pk], 'post'), ('share_disable', [link.pk], 'post')):
            r = getattr(self.client, method)(reverse(name, args=args))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn('/login/', r['Location'])

    def test_mutations_are_post_only(self):
        link = sharing.create_link(self.p, None)
        for name, args in (('share_create', []), ('share_update', [link.pk]), ('share_disable', [link.pk])):
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 405, name)

    # page
    def test_page_lists_links_and_qr_and_profile_url(self):
        link = sharing.create_link(self.p, None)
        r = self.client.get(reverse('share'))
        self.assertContains(r, link.key)
        self.assertContains(r, '<svg')
        self.assertContains(r, 'http://testserver/jane-doe/')

    def test_page_hides_inactive_and_other_users_links(self):
        mine = sharing.create_link(self.p, None)
        mine.active = False
        mine.save()
        theirs = sharing.create_link(self.other.profile, None)
        r = self.client.get(reverse('share'))
        self.assertNotContains(r, mine.key)
        self.assertNotContains(r, theirs.key)

    def test_open_profile_shows_copy_link(self):
        self.p.visibility = 'open'
        self.p.save()
        self.assertContains(self.client.get(reverse('share')), 'Copy link')

    # create
    def test_create_presets(self):
        for choice, delta in (('24h', datetime.timedelta(hours=24)), ('7d', datetime.timedelta(days=7)),
                              ('30d', datetime.timedelta(days=30))):
            self.post('share_create', {'expiry': choice})
            link = ShareLink.objects.filter(profile=self.p).latest('pk')
            self.assertAlmostEqual((link.expires_at - timezone.now()).total_seconds(),
                                   delta.total_seconds(), delta=30)

    def test_create_never(self):
        self.post('share_create', {'expiry': 'never'})
        self.assertIsNone(ShareLink.objects.get(profile=self.p).expires_at)

    def test_create_custom(self):
        day = (timezone.now() + datetime.timedelta(days=3)).date()
        self.post('share_create', {'expiry': 'custom', 'custom_date': day.isoformat()})
        self.assertEqual(ShareLink.objects.get(profile=self.p).expires_at.date(), day)

    def test_create_custom_past_rejected(self):
        r = self.post('share_create', {'expiry': 'custom', 'custom_date': '2001-01-01'})
        self.assertEqual(ShareLink.objects.count(), 0)
        self.assertEqual(r.status_code, 302)

    def test_create_invalid_choice_rejected(self):
        self.post('share_create', {'expiry': 'forever'})
        self.assertEqual(ShareLink.objects.count(), 0)

    def test_create_limit(self):
        for _ in range(sharing.MAX_ACTIVE_LINKS):
            sharing.create_link(self.p, None)
        self.post('share_create', {'expiry': 'never'})
        self.assertEqual(ShareLink.objects.filter(profile=self.p).count(), sharing.MAX_ACTIVE_LINKS)

    # update
    def test_change_expiry(self):
        link = sharing.create_link(self.p, None)
        self.post('share_update', {'expiry': '7d'}, [link.pk])
        link.refresh_from_db()
        self.assertIsNotNone(link.expires_at)

    def test_extend_reactivates_expired_link(self):
        link = sharing.create_link(self.p, timezone.now() - datetime.timedelta(days=1))
        self.post('share_update', {'expiry': '30d'}, [link.pk])
        link.refresh_from_db()
        self.assertTrue(link.is_usable(timezone.now()))

    def test_update_other_users_link_404(self):
        link = sharing.create_link(self.other.profile, None)
        self.assertEqual(self.post('share_update', {'expiry': '7d'}, [link.pk]).status_code, 404)
        link.refresh_from_db()
        self.assertIsNone(link.expires_at)

    # disable
    def test_disable(self):
        link = sharing.create_link(self.p, None)
        self.post('share_disable', args=[link.pk])
        link.refresh_from_db()
        self.assertFalse(link.active)
        self.p.bio = 'Distinctive-bio-text'
        self.p.save()
        self.client.logout()
        r = self.client.get(f'/jane-doe/?k={link.key}')
        self.assertContains(r, 'This profile is hidden')
        self.assertNotContains(r, 'Distinctive-bio-text')

    def test_disable_other_users_link_404(self):
        link = sharing.create_link(self.other.profile, None)
        self.assertEqual(self.post('share_disable', args=[link.pk]).status_code, 404)
        link.refresh_from_db()
        self.assertTrue(link.active)

    def test_dashboard_has_share_and_preview_links(self):
        r = self.client.get(reverse('dashboard'))
        self.assertContains(r, reverse('share'))
        self.assertContains(r, '/jane-doe/?preview=1')
