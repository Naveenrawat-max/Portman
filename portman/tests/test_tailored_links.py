"""F2 named private links with open tracking, and F4 tailored links."""
import datetime
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from portman import models as m
from portman.services import sharing, views_counter

from .helpers import PASSWORD

DAY = datetime.date(2020, 1, 1)
BROWSER = 'Mozilla/5.0 (X11; Linux) Firefox/130.0'


def make_project(profile, title, **extra):
    return m.Project.objects.create(
        profile=profile, title=title, description='d', tools_used='x', start_date=DAY, **extra)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'j@example.com', PASSWORD)
        self.p = self.user.profile
        self.alpha = make_project(self.p, 'Alpha-project', featured=True, live_url='https://alpha.example.com/')
        self.beta = make_project(self.p, 'Beta-project', live_url='https://beta.example.com/')
        self.other = User.objects.create_user('other-guy', 'o@example.com', PASSWORD).profile
        self.foreign = make_project(self.other, 'Foreign-project')

    def set_open(self):
        self.p.visibility = 'open'
        self.p.save()

    def visit(self, link=None, query='', ua=BROWSER, ip='1.2.3.4', method='get'):
        url = '/jane-doe/' + (f'?k={link.key}{query}' if link else '')
        return getattr(self.client, method)(url, HTTP_USER_AGENT=ua, REMOTE_ADDR=ip)


class OpenTrackingTests(Base):
    def setUp(self):
        super().setUp()
        self.link = sharing.create_link(self.p, None)

    def reload(self):
        self.link.refresh_from_db()
        return self.link

    def test_open_is_recorded_once_per_visitor_per_day(self):
        self.visit(self.link)
        first = self.reload().first_opened_at
        self.assertEqual(self.link.open_count, 1)
        self.assertEqual(self.link.last_opened_at, first)
        self.visit(self.link)
        self.assertEqual(self.reload().open_count, 1)
        self.visit(self.link, ip='9.9.9.9')
        self.assertEqual(self.reload().open_count, 2)
        self.assertEqual(self.link.first_opened_at, first)
        self.assertGreater(self.link.last_opened_at, first)

    def test_next_day_counts_again(self):
        request = mock.Mock(method='GET', META={'HTTP_USER_AGENT': BROWSER, 'REMOTE_ADDR': '1.2.3.4'})
        today = timezone.localdate()
        self.assertTrue(views_counter.record_open(self.link, request, today=today - datetime.timedelta(days=1)))
        self.assertTrue(views_counter.record_open(self.link, request, today=today))
        self.assertFalse(views_counter.record_open(self.link, request, today=today))
        self.assertEqual(self.reload().open_count, 2)

    def test_only_a_hash_is_stored(self):
        self.visit(self.link)
        row = m.ShareLinkOpen.objects.get()
        self.assertNotIn('1.2.3.4', row.visitor_hash)
        self.assertEqual(row.visitor_hash, views_counter.visitor_hash('1.2.3.4', BROWSER, timezone.localdate()))

    def test_bots_head_preview_and_owner_are_not_recorded(self):
        self.visit(self.link, ua='Slackbot-LinkExpanding')
        self.visit(self.link, ua='')
        self.visit(self.link, method='head')
        self.client.force_login(self.user)
        self.visit(self.link)
        self.visit(self.link, query='&preview=1')
        self.assertEqual(self.reload().open_count, 0)
        self.assertEqual(m.ShareLinkOpen.objects.count(), 0)

    def test_open_profile_with_key_is_tracked_and_stays_private(self):
        self.set_open()
        response = self.visit(self.link)
        self.assertEqual(self.reload().open_count, 1)
        self.assertEqual(response['X-Robots-Tag'], 'noindex, nofollow')
        self.assertEqual(response['Referrer-Policy'], 'no-referrer')
        self.assertIn('no-store', response['Cache-Control'])

    def test_expired_off_wrong_and_locked_keys_are_not_recorded(self):
        self.set_open()
        self.link.expires_at = timezone.now() - datetime.timedelta(days=1)
        self.link.save()
        self.visit(self.link)
        self.link.expires_at, self.link.active = None, False
        self.link.save()
        self.visit(self.link)
        self.client.get('/jane-doe/?k=wrong', HTTP_USER_AGENT=BROWSER)
        self.link.active = True
        self.link.save()
        self.p.locked_by_admin = True
        self.p.save()
        self.visit(self.link)
        self.assertEqual(self.reload().open_count, 0)

    def test_recording_failure_does_not_break_the_page(self):
        with mock.patch.object(views_counter, 'record_open', side_effect=RuntimeError), \
                self.assertLogs('portman.services.views_counter', 'ERROR'):
            self.assertContains(self.visit(self.link), 'Alpha-project')


class TailoredPageTests(Base):
    def setUp(self):
        super().setUp()
        self.link = sharing.create_link(self.p, None, projects=[self.beta])

    def test_visitor_with_key_sees_only_selected_projects(self):
        for is_open in (False, True):
            if is_open:
                self.set_open()
            response = self.visit(self.link)
            self.assertContains(response, 'Beta-project')
            self.assertNotContains(response, 'Alpha-project')
            self.assertNotContains(response, 'alpha.example.com')
            self.assertEqual(response.context['visible_project_ids'], {self.beta.pk})

    def test_link_without_selection_shows_all(self):
        link = sharing.create_link(self.p, None)
        response = self.visit(link)
        self.assertEqual(response.context['visible_project_ids'], {self.alpha.pk, self.beta.pk})
        self.assertContains(response, 'Alpha-project')

    def test_open_profile_without_key_shows_everything(self):
        self.set_open()
        response = self.visit()
        self.assertEqual(response.context['visible_project_ids'], {self.alpha.pk, self.beta.pk})

    def test_owner_preview_of_a_tailored_link(self):
        self.client.force_login(self.user)
        response = self.visit(self.link, query='&preview=1')
        self.assertEqual(response.context['visible_project_ids'], {self.beta.pk})

    def test_deleting_last_selected_project_turns_the_link_off(self):
        self.beta.delete()
        self.link.refresh_from_db()
        self.assertFalse(self.link.active)
        response = self.visit(self.link)
        self.assertContains(response, 'This profile is hidden')
        self.assertNotContains(response, 'Alpha-project')

    def test_deleting_one_of_several_keeps_the_link(self):
        self.link.projects.add(self.alpha)
        self.alpha.delete()
        self.link.refresh_from_db()
        self.assertTrue(self.link.active)
        self.assertEqual(list(self.link.projects.all()), [self.beta])

    def test_bulk_delete_of_all_selected_projects_turns_the_link_off(self):
        self.link.projects.add(self.alpha)
        plain = sharing.create_link(self.p, None)
        m.Project.objects.filter(profile=self.p).delete()
        self.link.refresh_from_db()
        plain.refresh_from_db()
        self.assertFalse(self.link.active)
        self.assertTrue(plain.active)

    def test_dashboard_delete_turns_the_link_off(self):
        self.client.force_login(self.user)
        self.client.post(reverse('delete_project', args=[self.beta.pk]))
        self.link.refresh_from_db()
        self.assertFalse(self.link.active)

    def test_link_turned_off_while_the_page_is_built_shows_no_projects(self):
        sharing.ShareLink.objects.filter(pk=self.link.pk).update(active=False)
        self.assertEqual(sharing.selected_project_ids(self.link), set())


class ShareDashboardTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def create(self, **data):
        return self.client.post(reverse('share_create'), {'expiry': 'never', **data})

    def test_create_with_label_and_projects(self):
        self.create(label='  Acme  ', projects=[self.beta.pk])
        link = m.ShareLink.objects.get()
        self.assertEqual(link.label, 'Acme')
        self.assertEqual(list(link.projects.all()), [self.beta])

    def test_create_rejects_foreign_bad_or_long_input(self):
        for data in ({'projects': [self.foreign.pk]}, {'projects': [self.beta.pk, self.foreign.pk]},
                     {'projects': ['abc']}, {'projects': ['999999']}, {'label': 'x' * 81}):
            self.assertRedirects(self.create(**data), reverse('share'))
            self.assertEqual(m.ShareLink.objects.count(), 0, data)

    def test_edit_label_and_projects(self):
        link = sharing.create_link(self.p, None, label='Old', projects=[self.alpha])
        url = reverse('share_details', args=[link.pk])
        self.client.post(url, {'label': 'New', 'projects': [self.beta.pk]})
        link.refresh_from_db()
        self.assertEqual((link.label, list(link.projects.all())), ('New', [self.beta]))
        self.client.post(url, {'label': 'New', 'projects': [self.foreign.pk]})
        self.assertEqual(list(link.projects.all()), [self.beta])
        self.client.post(url, {'label': ''})
        link.refresh_from_db()
        self.assertEqual((link.label, list(link.projects.all())), ('', []))

    def test_edit_is_owner_only_and_post_only(self):
        link = sharing.create_link(self.other, None)
        url = reverse('share_details', args=[link.pk])
        self.assertEqual(self.client.post(url, {'label': 'x'}).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.logout()
        self.assertIn('/login/', self.client.post(url)['Location'])

    def test_page_shows_label_opens_and_projects(self):
        link = sharing.create_link(self.p, None, label='Acme-recruiter', projects=[self.beta])
        m.ShareLink.objects.filter(pk=link.pk).update(
            open_count=3, first_opened_at=timezone.make_aware(datetime.datetime(2026, 1, 2, 9, 30)),
            last_opened_at=timezone.make_aware(datetime.datetime(2026, 3, 4, 17, 45)))
        response = self.client.get(reverse('share'))
        for text in ('Acme-recruiter', 'Opens: 3', '2 Jan 2026, 09:30', '4 Mar 2026, 17:45',
                     'remove the key', reverse('share_details', args=[link.pk])):
            self.assertContains(response, text)
        row = response.context['links'][0]
        self.assertEqual(row['selected_ids'], {self.beta.pk})
        self.assertEqual(list(response.context['projects']), [self.alpha, self.beta])
        self.assertNotContains(response, 'Foreign-project')

    def test_page_shows_unopened(self):
        sharing.create_link(self.p, None)
        self.assertContains(self.client.get(reverse('share')), 'Not opened yet')


class TailoredLinkNeverWidens(TestCase):
    def setUp(self):
        import datetime
        from django.utils import timezone
        user = User.objects.create_user('narrow', 'narrow@example.com', PASSWORD)
        self.profile = user.profile
        self.profile.visibility = 'open'
        self.profile.save()
        make = lambda title: m.Project.objects.create(
            profile=self.profile, title=title, description='d', tools_used='t', start_date=datetime.date(2022, 1, 1))
        self.shown, self.other = make('Shown Project'), make('Unshown Project')
        self.link = sharing.create_link(self.profile, None, projects=[self.shown])
        self.past = timezone.now() - datetime.timedelta(days=1)

    def test_limited_link_with_nothing_left_shows_no_projects(self):
        self.link.projects.clear()   # what two overlapping deletes can leave behind
        response = self.client.get(f'/narrow/?k={self.link.key}')
        self.assertNotContains(response, 'Shown Project')
        self.assertNotContains(response, 'Unshown Project')

    def test_expired_tailored_link_stays_limited_and_is_not_counted(self):
        self.link.expires_at = self.past
        self.link.save()
        response = self.client.get(f'/narrow/?k={self.link.key}', HTTP_USER_AGENT='Mozilla/5.0')
        self.assertContains(response, 'Shown Project')
        self.assertNotContains(response, 'Unshown Project')
        self.link.refresh_from_db()
        self.assertEqual(self.link.open_count, 0)

    def test_editing_to_no_projects_widens_on_purpose(self):
        sharing.update_details(self.link, 'all', [])
        self.assertIsNone(sharing.selected_project_ids(self.link))
