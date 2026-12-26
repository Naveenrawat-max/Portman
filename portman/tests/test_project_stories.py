"""F3 (project stories and demo video) and F5 (skills with proof)."""
import datetime

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from portman import models as m
from portman.services import link_previews, pdf, sections_public

from .helpers import PASSWORD
from .test_pdf_export import text_of

DAY = datetime.date(2020, 1, 1)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'j@example.com', PASSWORD)
        self.p = self.user.profile
        m.Profile.objects.filter(pk=self.p.pk).update(visibility='open')
        other = User.objects.create_user('other-guy', 'o@example.com', PASSWORD)
        self.foreign = self.project(other.profile, 'Foreign secret')

    def project(self, profile=None, title='Proj', **kw):
        return m.Project.objects.create(profile=profile or self.p, title=title, description='d',
                                        tools_used='x', start_date=DAY, **kw)

    def project_data(self, **kw):
        return {'title': 'T', 'description': 'd', 'tools_used': 'x', 'start_date': '2020-01-01', **kw}

    def page(self):
        return self.client.get(reverse('public_profile', args=['jane-doe']))


class ProjectFormTests(Base):
    def test_story_fields_saved(self):
        self.client.force_login(self.user)
        self.client.post(reverse('add_project'), self.project_data(
            problem='Slow', approach='Cache', outcome='Fast', video_url='https://youtu.be/dQw4w9WgXcQ'))
        obj = m.Project.objects.get(profile=self.p)
        self.assertEqual((obj.problem, obj.approach, obj.outcome, obj.video_url),
                         ('Slow', 'Cache', 'Fast', 'https://youtu.be/dQw4w9WgXcQ'))

    def test_story_length_cap_and_bad_video_scheme(self):
        self.client.force_login(self.user)
        r = self.client.post(reverse('add_project'), self.project_data(
            problem='a' * 3001, video_url='ftp://example.com/v'))
        self.assertIn('problem', r.context['form'].errors)
        self.assertIn('video_url', r.context['form'].errors)
        self.assertFalse(m.Project.objects.filter(profile=self.p).exists())


class SkillFormTests(Base):
    def test_only_own_projects_offered(self):
        mine = self.project(title='Mine')
        self.client.force_login(self.user)
        r = self.client.get(reverse('add_skill'))
        self.assertEqual(list(r.context['form'].fields['projects'].queryset), [mine])
        self.assertNotContains(r, 'Foreign secret')

    def test_add_and_edit_save_the_projects(self):
        a, b = self.project(title='A'), self.project(title='B')
        self.client.force_login(self.user)
        self.client.post(reverse('add_skill'), {'name': 'Go', 'level': 'Expert', 'projects': [a.pk]})
        skill = m.Skill.objects.get(profile=self.p)
        self.assertEqual(list(skill.projects.all()), [a])
        self.client.post(reverse('edit_skill', args=[skill.pk]),
                         {'name': 'Go', 'level': 'Expert', 'projects': [b.pk]})
        self.assertEqual(list(skill.projects.all()), [b])
        self.client.post(reverse('edit_skill', args=[skill.pk]), {'name': 'Go', 'level': 'Expert'})
        self.assertEqual(list(skill.projects.all()), [])

    def test_foreign_project_rejected(self):
        self.client.force_login(self.user)
        r = self.client.post(reverse('add_skill'),
                             {'name': 'Go', 'level': 'Expert', 'projects': [self.foreign.pk]})
        self.assertIn('projects', r.context['form'].errors)
        self.assertFalse(m.Skill.objects.filter(profile=self.p).exists())


class PublicStoryTests(Base):
    def test_story_anchor_and_embed(self):
        obj = self.project(problem='Slow pages', approach='Added cache', outcome='Ten times faster',
                           video_url='https://www.youtube.com/watch?v=dQw4w9WgXcQ')
        r = self.page()
        for text in ('Slow pages', 'Added cache', 'Ten times faster', f'id="project-{obj.pk}"'):
            self.assertContains(r, text)
        self.assertContains(r, 'src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"')
        self.assertContains(r, 'sandbox="allow-scripts allow-same-origin')
        self.assertContains(r, 'loading="lazy"')
        # The site policy is same-origin; players refuse to run without the origin.
        self.assertContains(r, 'referrerpolicy="strict-origin-when-cross-origin"')
        self.assertNotIn('Content-Security-Policy', r.headers)

    def test_unknown_video_url_is_a_link(self):
        self.project(video_url='https://example.com/demo')
        r = self.page()
        self.assertNotContains(r, '<iframe')
        self.assertContains(r, 'href="https://example.com/demo"')

    def test_no_story_markup_when_empty(self):
        self.project()
        r = self.page()
        self.assertNotContains(r, 'project-story')
        self.assertNotContains(r, '<iframe')

    def test_video_url_gets_a_link_preview(self):
        obj = self.project(video_url='https://example.com/demo')
        self.assertIn('https://example.com/demo', link_previews.urls_for(obj))
        self.assertIn('https://example.com/demo', link_previews.profile_urls(self.p))

    def test_hidden_card_shows_no_story(self):
        m.Profile.objects.filter(pk=self.p.pk).update(visibility='hidden')
        self.project(problem='Slow pages', video_url='https://youtu.be/dQw4w9WgXcQ')
        r = self.page()
        self.assertNotContains(r, 'Slow pages')
        self.assertNotContains(r, '<iframe')


class SkillProofTests(Base):
    def skill(self, name, *projects):
        s = m.Skill.objects.create(profile=self.p, name=name, level='Expert')
        s.projects.set(projects)
        return s

    def sections(self):
        return {key: items for key, _, items in sections_public.portfolio_sections(self.p)}

    def test_proof_lists_shown_projects_featured_first(self):
        a, b = self.project(title='A'), self.project(title='B', featured=True)
        self.skill('Go', a, b)
        self.skill('Rust')
        go, rust = self.sections()['skills']
        self.assertEqual(go.proof, [b, a])
        self.assertEqual(rust.proof, [])

    def test_skill_with_proof_links_to_anchor(self):
        a = self.project(title='Alpha')
        self.skill('Go', a)
        self.skill('Rust')
        r = self.page()
        self.assertContains(r, f'href="#project-{a.pk}"')
        self.assertContains(r, '<details', count=2)   # one skill with proof, plus the report box

    def test_queries_do_not_grow_with_skills(self):
        a = self.project()
        self.skill('S0', a)

        def count():
            with CaptureQueriesContext(connection) as ctx:
                self.page()
            return len(ctx)

        count()   # warm up: first view records rows
        one = count()
        for i in range(1, 6):
            self.skill(f'S{i}', a, self.project(title=f'P{i}'))
        self.assertEqual(count(), one)


class PdfStoryTests(Base):
    def test_story_text_in_every_template_but_not_video(self):
        self.project(problem='Slow pages', approach='Added cache', outcome='Ten times faster',
                     video_url='https://youtu.be/dQw4w9WgXcQ')
        for template in pdf.TEMPLATES:
            with self.subTest(template=template):
                text = text_of(pdf.build_resume_pdf(self.p, pdf.ExportOptions(template=template)))
                for want in ('Slow pages', 'Added cache', 'Ten times faster'):
                    self.assertIn(want, text)
                self.assertNotIn('youtu', text)

    def test_story_counts_toward_budget(self):
        for i in range(12):
            self.project(problem='a' * 3000, approach='b' * 3000, outcome='c' * 3000)
        with self.assertRaises(pdf.PdfTooLarge):
            pdf.build_resume_pdf(self.p, pdf.ExportOptions())
