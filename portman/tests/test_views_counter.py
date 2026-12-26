import datetime

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from portman import models as m
from portman.services import views_counter as vc

from .helpers import PASSWORD as PW
BROWSER = 'Mozilla/5.0 (X11; Linux) Firefox/130.0'


def req(ip='1.2.3.4', ua=BROWSER, method='get'):
    r = getattr(RequestFactory(), method)('/x/', HTTP_USER_AGENT=ua, REMOTE_ADDR=ip)
    return r


class IsBotTests(TestCase):
    def test_bots(self):
        for ua in ['Googlebot/2.1', 'Slackbot-LinkExpanding', 'facebookexternalhit/1.1', 'LinkPreview',
                   'Mozilla/5.0 (compatible; Bingbot)', 'some crawler', 'Spider', 'curl/8', '', 'python-requests/2']:
            self.assertTrue(vc.is_bot(ua), ua)

    def test_browser_is_not_bot(self):
        self.assertFalse(vc.is_bot(BROWSER))


class RecordTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('jane-doe', 'j@example.com', PW)
        self.p = self.user.profile
        self.today = timezone.localdate()

    def count(self):
        return sum(c.count for c in m.DailyViewCount.objects.filter(profile=self.p))

    def test_counts_once_per_visitor_per_day(self):
        self.assertTrue(vc.record_view(self.p, req()))
        self.assertFalse(vc.record_view(self.p, req()))
        self.assertEqual(self.count(), 1)

    def test_different_ip_or_ua_counts(self):
        vc.record_view(self.p, req())
        vc.record_view(self.p, req(ip='9.9.9.9'))
        vc.record_view(self.p, req(ua=BROWSER + ' x'))
        self.assertEqual(self.count(), 3)

    def test_head_and_bots_skipped(self):
        self.assertFalse(vc.record_view(self.p, req(method='head')))
        self.assertFalse(vc.record_view(self.p, req(ua='Googlebot')))
        self.assertEqual(self.count(), 0)

    def test_hash_is_not_raw_ip_and_depends_on_day(self):
        vc.record_view(self.p, req())
        row = m.ProfileView.objects.get()
        self.assertNotIn('1.2.3.4', row.visitor_hash)
        self.assertEqual(len(row.visitor_hash), 64)
        other = vc.visitor_hash('1.2.3.4', BROWSER, self.today + datetime.timedelta(days=1))
        self.assertNotEqual(row.visitor_hash, other)

    def test_next_day_counts_again(self):
        vc.record_view(self.p, req(), today=self.today - datetime.timedelta(days=1))
        vc.record_view(self.p, req(), today=self.today)
        self.assertEqual(self.count(), 2)

    def test_summary(self):
        for i, n in enumerate([5, 3, 2]):
            m.DailyViewCount.objects.create(profile=self.p, day=self.today - datetime.timedelta(days=[0, 6, 20][i]), count=n)
        m.DailyViewCount.objects.create(profile=self.p, day=self.today - datetime.timedelta(days=45), count=100)
        s = vc.summary(self.p, self.today)
        self.assertEqual(s, {'week': 8, 'month': 10})


class PurgeTests(TestCase):
    def test_purge_old_hashes_keeps_counts(self):
        u = User.objects.create_user('jane-doe', 'j@example.com', PW)
        p = u.profile
        m.DailyViewCount.objects.create(profile=p, day=timezone.localdate(), count=2)
        old = m.ProfileView.objects.create(profile=p, day=timezone.localdate(), visitor_hash='a' * 64)
        new = m.ProfileView.objects.create(profile=p, day=timezone.localdate(), visitor_hash='b' * 64)
        m.ProfileView.objects.filter(pk=old.pk).update(created_at=timezone.now() - datetime.timedelta(hours=25))
        call_command('purge_view_hashes')
        self.assertEqual(list(m.ProfileView.objects.values_list('pk', flat=True)), [new.pk])
        self.assertEqual(m.DailyViewCount.objects.get().count, 2)


class ViewIntegrationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'j@example.com', PW)
        self.p = self.user.profile
        m.Profile.objects.filter(pk=self.p.pk).update(visibility='open')
        self.url = reverse('public_profile', args=['jane-doe'])

    def total(self):
        return sum(c.count for c in m.DailyViewCount.objects.all())

    def test_anonymous_browser_counted_once(self):
        self.client.get(self.url, HTTP_USER_AGENT=BROWSER)
        self.client.get(self.url, HTTP_USER_AGENT=BROWSER)
        self.assertEqual(self.total(), 1)

    def test_head_bot_owner_preview_hidden_not_counted(self):
        self.client.head(self.url, HTTP_USER_AGENT=BROWSER)
        self.client.get(self.url, HTTP_USER_AGENT='Slackbot')
        self.client.login(username='jane-doe', password=PW)
        self.client.get(self.url, HTTP_USER_AGENT=BROWSER)
        self.client.logout()
        m.Profile.objects.filter(pk=self.p.pk).update(visibility='hidden')
        self.client.get(self.url, HTTP_USER_AGENT=BROWSER)
        self.assertEqual(self.total(), 0)

    def test_owner_preview_not_counted_even_when_open(self):
        self.client.login(username='jane-doe', password=PW)
        self.client.get(self.url + '?preview=1', HTTP_USER_AGENT=BROWSER)
        self.assertEqual(self.total(), 0)

    def test_other_logged_in_user_counted(self):
        User.objects.create_user('other-guy', 'o@example.com', PW)
        self.client.login(username='other-guy', password=PW)
        self.client.get(self.url, HTTP_USER_AGENT=BROWSER)
        self.assertEqual(self.total(), 1)

    def test_dashboard_shows_counts(self):
        m.DailyViewCount.objects.create(profile=self.p, day=timezone.localdate(), count=7)
        self.client.login(username='jane-doe', password=PW)
        r = self.client.get(reverse('dashboard'))
        self.assertEqual(r.context['views'], {'week': 7, 'month': 7})
        self.assertContains(r, 'Profile views')
