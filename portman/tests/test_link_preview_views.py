"""Link previews on the public profile, the dashboard and the refresh button."""
import datetime
import shutil
import tempfile
from unittest import mock
from urllib.parse import urlsplit

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from portman import models as m
from portman.services import images, link_fetch, link_previews as lp
from portman.tests.helpers import PASSWORD as PW
from portman.tests.test_images import make_image

DAY = datetime.date(2024, 1, 1)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.enterContext(override_settings(MEDIA_ROOT=tmp))
        self.user = User.objects.create_user('jane-doe', 'jane@example.com', PW, first_name='Jane')
        self.profile = self.user.profile
        m.Profile.objects.filter(pk=self.profile.pk).update(visibility='open')
        self.profile.refresh_from_db()

    def project(self, **kw):
        data = dict(profile=self.profile, title='Proj', description='d', start_date=DAY)
        data.update(kw)
        return m.Project.objects.create(**data)

    def preview(self, url, **kw):
        row = m.LinkPreview.objects.get(url_hash=lp.url_hash(lp.normalize_url(url)))
        for k, v in kw.items():
            setattr(row, k, v)
        row.save()
        return row

    def public(self):
        return self.client.get(reverse('public_profile', args=['jane-doe']))


class PublicCards(Base):
    def test_ok_preview_card(self):
        self.project(live_url='https://shop.example/app')
        row = self.preview('https://shop.example/app', status='ok', title='Shop App', description='Sells things',
                           site_name='ShopCo')
        row.image.save('x.webp', images.make_preview_thumbnail(make_image('PNG')))
        html = self.public().content.decode()
        for text in ('Shop App', 'Sells things', 'ShopCo'):
            self.assertIn(text, html)
        self.assertIn(f'src="{row.image.url}"', html)
        self.assertIn('alt="" loading="lazy"', html)
        self.assertIn('rel="noopener noreferrer nofollow ugc"', html)
        self.assertIn('target="_blank"', html)
        self.assertNotIn('shop.example/app" crossorigin', html)

    def test_never_hotlinks_third_party_images(self):
        self.project(live_url='https://shop.example/app')
        self.preview('https://shop.example/app', status='ok', title='T', final_url='https://shop.example/app')
        html = self.public().content.decode()
        self.assertNotIn('<img src="https://shop.example', html)

    def test_fallback_card_for_every_non_ok_status(self):
        for status in ('pending', 'failed', 'blocked'):
            m.Project.objects.all().delete()
            m.LinkPreview.objects.all().delete()
            self.project(live_url='https://www.linkedin.com/in/jane')
            self.preview('https://www.linkedin.com/in/jane', status=status, title='SHOULD NOT SHOW')
            html = self.public().content.decode()
            self.assertIn('www.linkedin.com', html, status)
            self.assertIn('https://www.linkedin.com/in/jane', html, status)
            self.assertNotIn('SHOULD NOT SHOW', html, status)
            self.assertNotIn('<img src="/media/previews', html, status)

    def test_ok_without_metadata_falls_back_to_hostname(self):
        self.project(live_url='https://bare.example/')
        self.preview('https://bare.example/', status='ok')
        self.assertContains(self.public(), 'bare.example')

    def test_malicious_metadata_is_escaped(self):
        self.project(live_url='https://evil.example/')
        self.preview('https://evil.example/', status='ok', title='<script>alert(1)</script>',
                     description='<img src=x onerror=alert(1)>', site_name='"><b>x</b>')
        html = self.public().content.decode()
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertNotIn('<img src=x onerror', html)
        self.assertNotIn('"><b>x</b>', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)

    def test_all_link_kinds_get_cards(self):
        self.profile.website = 'https://me.example/'
        self.profile.linkedin = 'https://www.linkedin.com/in/jane'
        self.profile.github = 'https://github.com/jane'
        self.profile.save()
        self.project(live_url='https://live.example/', repository_url='https://git.example/r')
        m.CustomLink.objects.create(profile=self.profile, label='Blog', url='https://blog.example/')
        m.Certification.objects.create(profile=self.profile, title='C', organization='O', issue_date=DAY,
                                       credential_url='https://cred.example/c')
        m.Publication.objects.create(profile=self.profile, title='P', publication_date=DAY, link='https://pub.example/p')
        for row in m.LinkPreview.objects.all():
            row.status, row.title = 'ok', f'Title of {urlsplit(row.url).hostname}'
            row.save()
        html = self.public().content.decode()
        for host in ('me.example', 'www.linkedin.com', 'github.com', 'live.example', 'git.example', 'blog.example',
                     'cred.example', 'pub.example'):
            self.assertIn(f'Title of {host}', html, host)
        for label in ('Website', 'GitHub', 'LinkedIn', 'Blog', 'Live', 'Code'):
            self.assertIn(label, html)

    def test_non_web_urls_get_no_link(self):
        m.Project.objects.create(profile=self.profile, title='P', description='d', start_date=DAY,
                                 live_url='javascript:alert(1)')
        self.assertNotContains(self.public(), 'javascript:alert(1)')

    def test_hidden_profile_shows_no_previews_to_visitors(self):
        self.project(live_url='https://secret.example/')
        self.preview('https://secret.example/', status='ok', title='Secret Title')
        m.Profile.objects.filter(pk=self.profile.pk).update(visibility='hidden')
        with mock.patch.object(lp, 'previews_for', side_effect=AssertionError('not for hidden profiles')):
            response = self.public()
        self.assertNotContains(response, 'Secret Title')
        self.assertNotContains(response, 'secret.example')
        self.client.login(username='jane-doe', password=PW)
        self.assertContains(self.public(), 'Secret Title')


class NoFetchOnPageView(Base):
    def guard(self):
        boom = AssertionError('network used during a page view')
        return (mock.patch.object(link_fetch, '_open', side_effect=boom),
                mock.patch.object(link_fetch.socket, 'getaddrinfo', side_effect=boom),
                mock.patch.object(link_fetch, 'fetch_preview', side_effect=boom),
                mock.patch.object(lp, 'refresh_row', side_effect=boom),
                mock.patch.object(lp, '_submit', side_effect=boom))

    def test_public_and_dashboard_views_make_no_outbound_calls(self):
        self.project(live_url='https://a.example/', repository_url='https://b.example/')
        self.client.login(username='jane-doe', password=PW)
        patches = self.guard()
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.assertEqual(self.public().status_code, 200)
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 200)
        self.client.logout()
        self.assertEqual(self.public().status_code, 200)

    def queries(self, name):
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(self.client.get(name).status_code, 200)
        return len(ctx)

    def test_query_count_does_not_grow_with_links(self):
        self.client.login(username='jane-doe', password=PW)
        self.project(live_url='https://a0.example/')
        public, dash = reverse('public_profile', args=['jane-doe']), reverse('dashboard')
        few = (self.queries(public), self.queries(dash))
        for i in range(1, 8):
            self.project(live_url=f'https://a{i}.example/', repository_url=f'https://r{i}.example/')
            m.CustomLink.objects.create(profile=self.profile, label=f'L{i}', url=f'https://l{i}.example/')
            m.Publication.objects.create(profile=self.profile, title='P', publication_date=DAY, link=f'https://p{i}.example/')
        for row in m.LinkPreview.objects.all()[:10]:
            row.status, row.title = 'ok', 'T'
            row.save()
        many = (self.queries(public), self.queries(dash))
        self.assertLessEqual(many[0], few[0] + 4)   # + the extra section lists, never per link
        self.assertEqual(many[1], few[1])


class Dashboard(Base):
    def setUp(self):
        super().setUp()
        self.client.login(username='jane-doe', password=PW)

    def test_chips_per_status(self):
        self.project(live_url='https://ok.example/', repository_url='https://bad.example/')
        m.CustomLink.objects.create(profile=self.profile, label='L', url='https://pending.example/')
        self.preview('https://ok.example/', status='ok')
        self.preview('https://bad.example/', status='failed')
        html = self.client.get(reverse('dashboard')).content.decode()
        self.assertIn('Preview ready', html)
        self.assertIn('Preview failed', html)
        self.assertIn('Preview pending', html)

    def test_refresh_button_present(self):
        response = self.client.get(reverse('dashboard'))
        self.assertContains(response, reverse('refresh_link_previews'))
        self.assertContains(response, 'Refresh previews')


@override_settings(LINK_PREVIEW_BACKGROUND=True)
class RefreshButton(Base):
    def setUp(self):
        super().setUp()
        self.client.login(username='jane-doe', password=PW)
        self.url = reverse('refresh_link_previews')

    def test_requires_login_and_post(self):
        self.client.logout()
        self.assertEqual(self.client.post(self.url).status_code, 302)
        self.client.login(username='jane-doe', password=PW)
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_queues_only_own_urls(self):
        other = User.objects.create_user('other-guy', 'o@example.com', PW)
        m.CustomLink.objects.create(profile=self.profile, label='x', url='https://mine.example/')
        m.CustomLink.objects.create(profile=other.profile, label='y', url='https://theirs.example/')
        m.LinkPreview.objects.update(status='failed', fail_count=2)
        with mock.patch.object(lp, '_submit') as submit, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.url, follow=True)
        self.assertRedirects(response, reverse('dashboard'))
        submit.assert_called_once_with(lp.url_hash('https://mine.example/'))
        self.assertEqual(m.LinkPreview.objects.get(url='https://mine.example/').status, 'pending')
        self.assertEqual(m.LinkPreview.objects.get(url='https://theirs.example/').status, 'failed')
        self.assertContains(response, 'Refreshing')

    def test_rate_limited_to_ten_per_hour_per_user(self):
        m.CustomLink.objects.create(profile=self.profile, label='x', url='https://mine.example/')
        with mock.patch.object(lp, 'requeue_for_profile', return_value=1) as requeue:
            for _ in range(10):
                self.client.post(self.url)
            response = self.client.post(self.url, follow=True)
            self.assertEqual(requeue.call_count, 10)
        self.assertContains(response, 'Too many')
        # another user is unaffected
        User.objects.create_user('bob-b', 'b@example.com', PW)
        self.client.logout()
        self.client.login(username='bob-b', password=PW)
        with mock.patch.object(lp, 'requeue_for_profile', return_value=0) as requeue:
            self.client.post(self.url)
        requeue.assert_called_once()


class AdminAndDocs(Base):
    def test_admin_action_resets_to_pending(self):
        from django.contrib import admin
        from portman.admin import LinkPreviewAdmin
        self.project(live_url='https://a.example/')
        row = self.preview('https://a.example/', status='failed', fail_count=4,
                           next_refresh_at=datetime.datetime(2030, 1, 1, tzinfo=datetime.timezone.utc))
        model_admin = LinkPreviewAdmin(m.LinkPreview, admin.site)
        model_admin.message_user = mock.Mock()
        model_admin.reset_to_pending(None, m.LinkPreview.objects.all())
        row.refresh_from_db()
        self.assertEqual((row.status, row.fail_count, row.next_refresh_at), ('pending', 0, None))
        self.assertFalse(model_admin.has_add_permission(None))
        self.assertIn('reset_to_pending', model_admin.actions)
        self.assertEqual(set(model_admin.list_display) >= {'status', 'url', 'fetched_at'}, True)

    def test_privacy_page_mentions_fetching(self):
        self.assertContains(self.client.get(reverse('privacy')), 'public metadata')
