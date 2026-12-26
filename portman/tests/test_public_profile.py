import datetime
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import resolve, reverse
from django.utils import timezone

from portman import models as m
from portman.services import sharing
from portman.tests.test_images import make_image

EMAIL = 'secret-mail@example.com'
PHONE = '+15550001111'
from .helpers import PASSWORD as PW
MEDIA = tempfile.mkdtemp()


def url(name='jane-doe'):
    return reverse('public_profile', args=[name])


@override_settings(MEDIA_ROOT=MEDIA)
class ProfilePageBase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', EMAIL, PW, first_name='Jane', last_name='Doe')
        self.p = self.user.profile
        self.p.phone_number = PHONE
        self.p.headline = 'Backend engineer'
        self.p.bio = 'I build APIs.'
        self.p.location = 'Berlin'
        self.p.github = 'https://github.com/jane'
        self.p.save()
        self.stranger = User.objects.create_user('other-guy', 'o@example.com', PW)

    def set_vis(self, v):
        m.Profile.objects.filter(pk=self.p.pk).update(visibility=v)
        self.p.refresh_from_db()


class VisibilityMatrixTests(ProfilePageBase):
    def test_open_anonymous_full_indexable(self):
        self.set_vis('open')
        r = self.client.get(url())
        self.assertContains(r, 'Backend engineer')
        self.assertContains(r, 'I build APIs.')
        self.assertNotIn('X-Robots-Tag', r.headers)
        self.assertNotContains(r, 'noindex')

    def test_open_other_user_full(self):
        self.set_vis('open')
        self.client.force_login(self.stranger)
        self.assertContains(self.client.get(url()), 'I build APIs.')

    def test_hidden_anonymous_card(self):
        r = self.client.get(url())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'This profile is hidden')
        self.assertContains(r, 'Backend engineer')
        self.assertNotContains(r, 'I build APIs.')
        self.assertNotContains(r, 'Berlin')
        self.assertEqual(r.headers['X-Robots-Tag'], 'noindex, nofollow')
        self.assertContains(r, 'content="noindex')

    def test_hidden_other_user_card(self):
        self.client.force_login(self.stranger)
        r = self.client.get(url())
        self.assertContains(r, 'This profile is hidden')
        self.assertNotContains(r, 'I build APIs.')

    def test_hidden_owner_full_with_banner_noindex(self):
        self.client.force_login(self.user)
        r = self.client.get(url())
        self.assertContains(r, 'I build APIs.')
        self.assertContains(r, 'Only you can see')
        self.assertEqual(r.headers['X-Robots-Tag'], 'noindex, nofollow')

    def test_open_owner_no_banner(self):
        self.set_vis('open')
        self.client.force_login(self.user)
        r = self.client.get(url())
        self.assertContains(r, 'I build APIs.')
        self.assertNotContains(r, 'Only you can see')

    def test_unknown_user_404(self):
        self.assertEqual(self.client.get(url('nobody-here')).status_code, 404)

    def test_inactive_user_404(self):
        self.set_vis('open')
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.client.get(url()).status_code, 404)

    def test_uppercase_redirects_to_canonical(self):
        self.set_vis('open')
        r = self.client.get('/Jane-Doe/')
        self.assertRedirects(r, '/jane-doe/', status_code=301, fetch_redirect_response=False)

    def test_wrong_method_not_allowed(self):
        self.assertEqual(self.client.post(url()).status_code, 405)

    def test_head_allowed(self):
        self.set_vis('open')
        self.assertEqual(self.client.head(url()).status_code, 200)


class PreviewTests(ProfilePageBase):
    def test_owner_preview_sees_visitor_view_of_hidden(self):
        self.client.force_login(self.user)
        r = self.client.get(url() + '?preview=1')
        self.assertContains(r, 'This profile is hidden')
        self.assertNotContains(r, 'I build APIs.')
        self.assertContains(r, 'Preview')

    def test_owner_preview_of_open_has_no_owner_banner_but_noindex(self):
        self.set_vis('open')
        self.client.force_login(self.user)
        r = self.client.get(url() + '?preview=1')
        self.assertContains(r, 'I build APIs.')
        self.assertContains(r, 'Back to dashboard')
        self.assertEqual(r.headers['X-Robots-Tag'], 'noindex, nofollow')

    def test_preview_param_ignored_for_non_owner(self):
        self.set_vis('open')
        self.client.force_login(self.stranger)
        r = self.client.get(url() + '?preview=1')
        self.assertNotContains(r, 'Back to dashboard')
        self.assertNotIn('X-Robots-Tag', r.headers)


class KeyTests(ProfilePageBase):
    def test_valid_key_shows_full_hidden_profile(self):
        link = sharing.create_link(self.p, None)
        r = self.client.get(url() + '?k=' + link.key)
        self.assertContains(r, 'I build APIs.')
        self.assertEqual(r.headers['X-Robots-Tag'], 'noindex, nofollow')
        self.assertEqual(r.headers['Referrer-Policy'], 'no-referrer')
        self.assertIn('no-store', r.headers['Cache-Control'])

    def test_future_expiry_ok(self):
        link = sharing.create_link(self.p, timezone.now() + datetime.timedelta(hours=1))
        self.assertContains(self.client.get(url() + '?k=' + link.key), 'I build APIs.')

    def test_expired_shows_card_and_message(self):
        link = sharing.create_link(self.p, timezone.now() - datetime.timedelta(minutes=1))
        r = self.client.get(url() + '?k=' + link.key)
        self.assertContains(r, 'This link has expired')
        self.assertContains(r, 'This profile is hidden')
        self.assertNotContains(r, 'I build APIs.')

    def test_disabled_key_card_without_expired_message(self):
        link = sharing.create_link(self.p, None)
        link.active = False
        link.save()
        r = self.client.get(url() + '?k=' + link.key)
        self.assertContains(r, 'This profile is hidden')
        self.assertNotContains(r, 'This link has expired')
        self.assertNotContains(r, 'I build APIs.')

    def test_wrong_key_card(self):
        sharing.create_link(self.p, None)
        r = self.client.get(url() + '?k=wrong')
        self.assertContains(r, 'This profile is hidden')
        self.assertNotContains(r, 'I build APIs.')

    def test_key_of_other_profile_does_not_work(self):
        link = sharing.create_link(self.stranger.profile, None)
        r = self.client.get(url() + '?k=' + link.key)
        self.assertNotContains(r, 'I build APIs.')

    def test_open_profile_with_dead_key_still_open_but_noindex(self):
        self.set_vis('open')
        r = self.client.get(url() + '?k=wrong')
        self.assertContains(r, 'I build APIs.')
        self.assertEqual(r.headers['X-Robots-Tag'], 'noindex, nofollow')


class NoLeakTests(ProfilePageBase):
    def fill(self):
        self.p.show_salary = False
        self.p.expected_salary = 123456
        self.p.save()
        m.CustomLink.objects.create(profile=self.p, label='Blog', url='https://blog.example.com')

    def test_no_pii_in_any_view(self):
        self.fill()
        link = sharing.create_link(self.p, None)
        for vis in ('open', 'hidden'):
            self.set_vis(vis)
            for target in (url(), url() + '?k=' + link.key, url() + '?k=zzz'):
                body = self.client.get(target).content.decode()
                self.assertNotIn(EMAIL, body)
                self.assertNotIn(PHONE, body)
                self.assertNotIn('123456', body)
            self.client.force_login(self.user)
            body = self.client.get(url()).content.decode()
            self.assertNotIn(EMAIL, body)
            self.assertNotIn(PHONE, body)
            self.client.logout()

    def test_links_shown_on_full_page(self):
        self.fill()
        self.set_vis('open')
        r = self.client.get(url())
        self.assertContains(r, 'https://github.com/jane')
        self.assertContains(r, 'https://blog.example.com')
        self.assertContains(r, 'rel="noopener noreferrer nofollow ugc"')

    def test_salary_only_when_enabled(self):
        self.fill()
        self.set_vis('open')
        self.assertNotContains(self.client.get(url()), '123456')
        self.p.show_salary = True
        self.p.save()
        self.assertContains(self.client.get(url()), '123,456')


class SectionTests(ProfilePageBase):
    IDS = ['job-preferences', 'featured_projects', 'projects', 'work_experiences', 'education',
           'skills', 'tools', 'certifications', 'publications', 'achievements']

    def section_ids(self, body):
        import re
        return re.findall(r'<section[^>]* id="([^"]+)"', body)

    def test_empty_profile_has_no_sections(self):
        self.set_vis('open')
        body = self.client.get(url()).content.decode()
        for sid in self.IDS:
            self.assertNotIn(f'id="{sid}"', body)

    def test_all_sections_in_prd_order(self):
        self.set_vis('open')
        d = datetime.date(2020, 1, 1)
        self.p.open_to_work = True
        self.p.preferred_locations = 'Berlin, Remote'
        self.p.remote_preference = 'hybrid'
        self.p.save()
        m.Achievement.objects.create(profile=self.p, title='Award', description='d', date=d)
        m.Publication.objects.create(profile=self.p, title='Paper', description='d', publication_date=d)
        m.Certification.objects.create(profile=self.p, title='AWS', organization='A', issue_date=d)
        m.ToolTechnology.objects.create(profile=self.p, name='Git', category='VCS')
        m.Skill.objects.create(profile=self.p, name='Python', level='Expert')
        m.Education.objects.create(user_profile=self.p, school_name='MIT', degree='BSc',
                                   start_date=2015, end_date=2019)
        m.WorkExperience.objects.create(profile=self.p, company_name='Acme', position='Dev', start_date=d)
        m.Project.objects.create(profile=self.p, title='Plain', description='d', tools_used='x', start_date=d)
        m.Project.objects.create(profile=self.p, title='Star', description='d', tools_used='x',
                                 start_date=d, featured=True, position=5)
        body = self.client.get(url()).content.decode()
        self.assertEqual(self.section_ids(body), self.IDS)
        self.assertLess(body.index('Jane Doe'), body.index('id="job-preferences"'))
        feat = body[body.index('id="featured_projects"'):body.index('id="projects"')]
        rest = body[body.index('id="projects"'):body.index('id="work_experiences"')]
        self.assertIn('Star', feat)
        self.assertNotIn('Plain', feat)
        self.assertIn('Plain', rest)
        self.assertNotIn('Star', rest)
        self.assertIn('Berlin, Remote', body)
        self.assertIn('Hybrid', body)

    def test_featured_only_has_no_empty_projects_section(self):
        self.set_vis('open')
        m.Project.objects.create(profile=self.p, title='Star', description='d', tools_used='x',
                                 start_date=datetime.date(2020, 1, 1), featured=True)
        ids = self.section_ids(self.client.get(url()).content.decode())
        self.assertEqual(ids, ['featured_projects'])

    def test_job_preferences_salary_only_if_shown(self):
        self.set_vis('open')
        self.p.open_to_work = True
        self.p.expected_salary = 98765
        self.p.save()
        self.assertNotContains(self.client.get(url()), '98,765')
        self.p.show_salary = True
        self.p.save()
        self.assertContains(self.client.get(url()), '98,765')

    def test_project_images_rendered(self):
        self.set_vis('open')
        proj = m.Project.objects.create(profile=self.p, title='Proj1', description='d', tools_used='x',
                                        start_date=datetime.date(2020, 1, 1))
        m.ProjectImage.objects.create(
            project=proj, image=SimpleUploadedFile('a.png', make_image('PNG'), 'image/png'), caption='Shot')
        self.assertContains(self.client.get(url()), 'Shot')


class HiddenPhotoTests(ProfilePageBase):
    def give_photo(self):
        self.p.profile_picture.save('face.png', SimpleUploadedFile('face.png', make_image('PNG'), 'image/png'))
        self.p.save()

    def test_hidden_card_never_links_original_photo(self):
        self.give_photo()
        r = self.client.get(url())
        self.assertNotContains(r, self.p.profile_picture.url)
        self.assertContains(r, 'data:image/jpeg;base64,')
        self.assertContains(r, 'blur(')

    def test_hidden_card_placeholder_without_photo(self):
        r = self.client.get(url())
        self.assertNotContains(r, 'data:image')
        self.assertContains(r, 'fa-user')

    def test_open_page_uses_real_photo(self):
        self.give_photo()
        self.set_vis('open')
        self.assertContains(self.client.get(url()), self.p.profile_picture.url)


class SeoTests(ProfilePageBase):
    def test_open_graph_and_twitter_tags(self):
        self.give = None
        self.set_vis('open')
        r = self.client.get(url())
        self.assertContains(r, '<meta property="og:title"')
        self.assertContains(r, 'property="og:description" content="Backend engineer')
        self.assertContains(r, 'name="twitter:card"')
        self.assertContains(r, 'rel="canonical"')

    def test_hidden_og_has_no_headline_leak_of_bio_or_photo(self):
        r = self.client.get(url())
        self.assertNotContains(r, 'og:image')
        self.assertNotContains(r, 'I build APIs.')

    def test_robots_txt(self):
        r = self.client.get('/robots.txt')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'].split(';')[0], 'text/plain')
        self.assertContains(r, 'Disallow: /dashboard/')

    @override_settings(DEBUG=False)
    def test_404_template_is_site_page(self):
        r = self.client.get('/nope/nope/nope/')
        self.assertContains(r, 'Page not found', status_code=404)

    def test_500_template_renders(self):
        from django.template.loader import render_to_string
        self.assertIn('Something went wrong', render_to_string('500.html'))


class RoutingTests(ProfilePageBase):
    def test_real_routes_not_shadowed(self):
        for path in ('/dashboard/', '/login/', '/register/', '/privacy/', '/terms/', '/verify/sent/',
                     '/admin/', '/robots.txt', '/'):
            self.assertNotEqual(resolve(path).url_name, 'public_profile', path)

    def test_admin_still_reachable(self):
        self.assertEqual(self.client.get('/admin/').status_code, 302)

    def test_old_user_route_gone(self):
        self.assertEqual(self.client.get('/user/%d/' % self.p.pk).status_code, 404)


class LandingTests(ProfilePageBase):
    def test_home_has_no_directory(self):
        self.set_vis('open')
        r = self.client.get(reverse('home'))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'jane-doe')
        self.assertNotContains(r, EMAIL)


class QueryBoundTests(ProfilePageBase):
    def test_query_count_bounded_with_lots_of_data(self):
        self.set_vis('open')
        d = datetime.date(2020, 1, 1)
        for i in range(5):
            proj = m.Project.objects.create(profile=self.p, title=f'P{i}', description='d',
                                            tools_used='x', start_date=d)
            m.ProjectImage.objects.create(
                project=proj, image=SimpleUploadedFile(f'{i}.png', make_image('PNG'), 'image/png'))
            m.WorkExperience.objects.create(profile=self.p, company_name=f'C{i}', position='Dev', start_date=d)
            m.Skill.objects.create(profile=self.p, name=f'S{i}', level='Expert')
            m.Education.objects.create(user_profile=self.p, school_name=f'E{i}', degree='B',
                                       start_date=2010, end_date=2012)
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(url())
        self.assertLessEqual(len(ctx), 14)
