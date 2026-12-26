import datetime
import io
import os
import tempfile

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from pypdf import PdfReader

from portman import models as m
from portman.services import pdf

from .helpers import PASSWORD as PW
D = datetime.date


def text_of(response_or_bytes):
    data = getattr(response_or_bytes, 'content', response_or_bytes)
    return '\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)


class PdfBase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'secret.jane@example.com', PW,
                                             first_name='Jane', last_name='Doe')
        self.p = self.user.profile
        self.p.headline = 'Backend engineer'
        self.p.bio = 'I build reliable services.'
        self.p.phone_number = '+15550001111'
        self.p.location = 'Berlin'
        self.p.save()
        self.job = m.WorkExperience.objects.create(
            profile=self.p, company_name='Acme Corp', position='Developer',
            start_date=D(2020, 1, 1), end_date=D(2021, 1, 1), description='Built APIs')
        self.job2 = m.WorkExperience.objects.create(
            profile=self.p, company_name='Globex Inc', position='Lead', start_date=D(2021, 2, 1),
            is_current=True)
        self.proj = m.Project.objects.create(
            profile=self.p, title='Rocket Tracker', description='Tracks rockets', tools_used='Django',
            start_date=D(2022, 1, 1))
        self.edu = m.Education.objects.create(
            user_profile=self.p, school_name='MIT', degree='BSc', start_date=2012, end_date=2016)
        self.skill = m.Skill.objects.create(profile=self.p, name='Python', level='Expert')
        self.tool = m.ToolTechnology.objects.create(profile=self.p, name='Docker', category='Other')
        self.link = m.CustomLink.objects.create(profile=self.p, label='Blog', url='https://blog.example.com')
        self.cert = m.Certification.objects.create(
            profile=self.p, title='AWS Architect', organization='Amazon', issue_date=D(2021, 1, 1))
        self.other = User.objects.create_user('other-guy', 'o@example.com', PW)
        self.foreign = m.WorkExperience.objects.create(
            profile=self.other.profile, company_name='Foreign Ltd', position='Spy', start_date=D(2019, 1, 1))
        self.client.force_login(self.user)
        self.url = reverse('export_pdf')

    def post(self, data=None):
        base = {'template': 'classic', 'page_size': 'a4'}
        base.update(data or {})
        return self.client.post(self.url, base)


class ExportViewTests(PdfBase):
    def test_requires_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertEqual(self.client.post(self.url, {}).status_code, 302)

    def test_get_shows_page_with_own_entries_only(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Acme Corp')
        self.assertNotContains(r, 'Foreign Ltd')
        self.assertContains(r, 'name="include_email"')
        self.assertNotContains(r, 'name="include_email" checked')

    def test_each_template_returns_pdf_with_text(self):
        for tpl in ('classic', 'modern', 'compact'):
            for size in ('a4', 'letter'):
                with self.subTest(tpl=tpl, size=size):
                    r = self.post({'template': tpl, 'page_size': size, 'sections': ['summary', 'work_experience',
                                   'project', 'education', 'skill', 'technology', 'link']})
                    self.assertEqual(r.status_code, 200)
                    self.assertEqual(r['Content-Type'], 'application/pdf')
                    self.assertIn('attachment', r['Content-Disposition'])
                    self.assertTrue(r.content.startswith(b'%PDF'))
                    t = text_of(r)
                    for needle in ('Jane Doe', 'Acme Corp', 'Rocket Tracker', 'MIT', 'Python', 'Docker'):
                        self.assertIn(needle, t)

    def test_page_size(self):
        a4 = PdfReader(io.BytesIO(self.post({'page_size': 'a4', 'sections': ['skill']}).content)).pages[0]
        us = PdfReader(io.BytesIO(self.post({'page_size': 'letter', 'sections': ['skill']}).content)).pages[0]
        self.assertAlmostEqual(float(a4.mediabox.width), 595, delta=2)
        self.assertAlmostEqual(float(us.mediabox.width), 612, delta=2)

    def test_unticked_sections_excluded(self):
        t = text_of(self.post({'sections': ['skill']}))
        self.assertIn('Python', t)
        self.assertNotIn('Acme Corp', t)
        self.assertNotIn('Rocket Tracker', t)
        self.assertNotIn('MIT', t)

    def test_entry_selection(self):
        t = text_of(self.post({'sections': ['work_experience'], 'listed': ['work_experience'],
                               'entry_work_experience': [str(self.job.pk)]}))
        self.assertIn('Acme Corp', t)
        self.assertNotIn('Globex Inc', t)

    def test_all_entries_unticked_drops_section(self):
        t = text_of(self.post({'sections': ['work_experience', 'skill'], 'listed': ['work_experience']}))
        self.assertNotIn('Acme Corp', t)
        self.assertNotIn('Work experience', t)
        self.assertIn('Python', t)

    def test_foreign_entry_ids_ignored(self):
        t = text_of(self.post({'sections': ['work_experience'], 'listed': ['work_experience'],
                               'entry_work_experience': [str(self.foreign.pk), str(self.job.pk)]}))
        self.assertNotIn('Foreign Ltd', t)
        self.assertIn('Acme Corp', t)

    def test_email_and_phone_off_by_default(self):
        for tpl in ('classic', 'modern', 'compact'):
            t = text_of(self.post({'template': tpl, 'sections': ['skill']}))
            self.assertNotIn('secret.jane@example.com', t)
            self.assertNotIn('+15550001111', t)

    def test_email_and_phone_when_toggled(self):
        for tpl in ('classic', 'modern', 'compact'):
            t = text_of(self.post({'template': tpl, 'include_email': 'on', 'include_phone': 'on',
                                   'sections': ['skill']}))
            self.assertIn('secret.jane@example.com', t)
            self.assertIn('+15550001111', t)
        t = text_of(self.post({'include_email': 'on', 'sections': ['skill']}))
        self.assertNotIn('+15550001111', t)

    def test_footer_has_profile_url(self):
        with override_settings(SITE_URL='https://portman.example'):
            t = text_of(self.post({'sections': ['skill']}))
        self.assertIn('https://portman.example/jane-doe/', t)

    def test_html_is_escaped(self):
        self.p.bio = '<b>bold</b> & <script>alert(1)</script>'
        self.p.save()
        t = text_of(self.post({'sections': ['summary']}))
        self.assertIn('<script>alert(1)</script>', t)  # shown literally, not interpreted
        self.assertIn('<b>bold</b>', t)

    def test_invalid_options_rejected(self):
        self.assertEqual(self.post({'template': 'evil'}).status_code, 400)
        self.assertEqual(self.post({'page_size': 'tabloid'}).status_code, 400)
        self.assertEqual(self.post({'sections': ['nope']}).status_code, 400)

    def test_rate_limited_per_user(self):
        for _ in range(10):
            self.assertEqual(self.post({'sections': ['skill']}).status_code, 200)
        self.assertEqual(self.post({'sections': ['skill']}).status_code, 429)
        self.client.force_login(self.other)
        self.assertEqual(self.post({'sections': ['skill']}).status_code, 200)

    def test_empty_profile_still_works(self):
        self.client.force_login(self.other)
        r = self.post({'sections': ['work_experience']})
        self.assertEqual(r.status_code, 200)

    def test_old_route_removed(self):
        from django.urls import NoReverseMatch
        with self.assertRaises(NoReverseMatch):
            reverse('export_resume_pdf')

    def test_dashboard_links_to_export(self):
        self.assertContains(self.client.get(reverse('dashboard')), self.url)


class LinkCallbackTests(SimpleTestCase):
    def test_allows_only_media_and_static_roots(self):
        with tempfile.TemporaryDirectory() as media, tempfile.TemporaryDirectory() as static:
            open(os.path.join(media, 'a.png'), 'wb').close()
            with override_settings(MEDIA_ROOT=media, STATIC_ROOT=static, MEDIA_URL='/media/'):
                self.assertEqual(pdf.link_callback('/media/a.png', ''), os.path.join(media, 'a.png'))
                for bad in ('/etc/passwd', 'file:///etc/passwd', 'http://169.254.169.254/x',
                            'https://evil.example/x.png', '/media/../../etc/passwd',
                            '/media/missing.png', '//evil.example/x'):
                    self.assertIsNone(pdf.link_callback(bad, ''), bad)

    def test_symlink_escape_refused(self):
        with tempfile.TemporaryDirectory() as media, tempfile.TemporaryDirectory() as outside:
            secret = os.path.join(outside, 's.png')
            open(secret, 'wb').close()
            os.symlink(secret, os.path.join(media, 'l.png'))
            with override_settings(MEDIA_ROOT=media, STATIC_ROOT=media, MEDIA_URL='/media/'):
                self.assertIsNone(pdf.link_callback('/media/l.png', ''))


class LayoutTests(PdfBase):
    def test_modern_sidebar_holds_contact(self):
        t = text_of(self.post({'template': 'modern', 'include_email': 'on', 'sections': ['skill']}))
        self.assertIn('Contact', t)
        self.assertIn('secret.jane@example.com', t)

    def test_multi_page_has_footer_on_each_page(self):
        for i in range(80):
            m.WorkExperience.objects.create(profile=self.p, company_name=f'Company{i}', position='Dev',
                                            start_date=D(2020, 1, 1), description='word ' * 40)
        r = self.post({'sections': ['work_experience']})
        pages = PdfReader(io.BytesIO(r.content)).pages
        self.assertGreater(len(pages), 1)
        for page in pages:
            self.assertIn('/jane-doe/', page.extract_text())

    def test_classic_has_no_table_or_image(self):
        from django.template.loader import get_template
        src = open(get_template('pdf/classic.html').origin.name).read()
        self.assertNotIn('<table', src)
        self.assertNotIn('<img', src)


def font_sizes(data):
    sizes = []

    def visitor(text, cm, tm, font_dict, font_size):
        if text.strip():
            sizes.append(font_size * (abs(tm[3]) or 1) * (abs(cm[3]) or 1))

    for page in PdfReader(io.BytesIO(data)).pages:
        page.extract_text(visitor_text=visitor)
    return sizes


class ModernLongResumeTests(PdfBase):
    def test_twenty_jobs_paginate_readably(self):
        for i in range(20):
            m.WorkExperience.objects.create(profile=self.p, company_name=f'LongCo{i}', position='Dev',
                                            start_date=D(2010, 1, 1), description='word ' * 60)
        r = self.post({'template': 'modern', 'sections': ['work_experience', 'skill']})
        reader = PdfReader(io.BytesIO(r.content))
        self.assertGreater(len(reader.pages), 1)
        for page in reader.pages:
            self.assertGreater(len(page.extract_text().strip()), 50)
        self.assertGreaterEqual(min(font_sizes(r.content)), 5.9)
        t = text_of(r)
        self.assertIn('LongCo0', t)
        self.assertIn('LongCo19', t)

    def test_sidebar_content_not_lost_when_long(self):
        for i in range(60):
            m.CustomLink.objects.create(profile=self.p, label=f'Lnk{i}', url=f'https://x.example.com/{i}')
        t = text_of(self.post({'template': 'modern', 'sections': ['link']}))
        self.assertIn('Lnk0', t)
        self.assertIn('Lnk59', t)


class UnicodeTests(PdfBase):
    def test_non_latin1_names_extract(self):
        self.user.first_name, self.user.last_name = 'Łukasz', 'Dvořák'
        self.user.save()
        for tpl in pdf.TEMPLATES:
            t = text_of(self.post({'template': tpl}))
            self.assertIn('Łukasz Dvořák', t, tpl)

    def test_cyrillic_and_greek(self):
        self.p.headline = 'Инженер Ελληνικά'
        self.p.save()
        self.assertIn('Инженер Ελληνικά', text_of(self.post()))


class HardeningFixTests(PdfBase):
    def test_weird_entry_ids_do_not_500(self):
        r = self.post({'listed': ['work_experience'], 'sections': ['work_experience'],
                       'entry_work_experience': ['²', '9' * 5000, 'x']})
        self.assertLess(r.status_code, 500)

    def test_renderer_exception_maps_to_pdf_error(self):
        from unittest import mock
        with mock.patch('portman.services.pdf.pisa.CreatePDF', side_effect=RuntimeError('boom')):
            with self.assertRaises(pdf.PdfError):
                pdf.build_resume_pdf(self.p, pdf.ExportOptions())
            r = self.post()
        self.assertContains(r, 'Could not build the PDF', status_code=500)

    def test_resource_policy_blocks_files_and_remote(self):
        policy = pdf.resource_policy()
        from xhtml2pdf.config.resources import ResourceAccessError
        for bad in ('/etc/passwd', 'file:///etc/passwd', 'http://example.com/x.png'):
            with self.assertRaises(ResourceAccessError):
                (policy.check_url(bad) if bad.startswith('http') else policy.check_path(__import__('pathlib').Path(bad)))
        policy.check_path(__import__('pathlib').Path(pdf.FONT_DIR) / 'DejaVuSans.ttf')


class PdfSizeLimitTests(PdfBase):
    """Oversized text must be refused before rendering, including rows saved earlier."""

    def test_oversized_saved_rows_rejected_before_render(self):
        from unittest import mock
        m.Project.objects.filter(pk=self.proj.pk).update(description='x ' * 200000)
        with mock.patch('portman.services.pdf.pisa.CreatePDF') as render:
            r = self.post({'sections': ['project']})
        render.assert_not_called()
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, 'too long', status_code=400)

    def test_build_raises_pdf_too_large(self):
        m.Achievement.objects.create(profile=self.p, title='t', date=D(2020, 1, 1),
                                     description='y' * 150000)
        with self.assertRaises(pdf.PdfTooLarge):
            pdf.build_resume_pdf(self.p, pdf.ExportOptions(sections=('achievement',)))

    def test_many_short_lines_rejected(self):
        m.Achievement.objects.create(profile=self.p, title='t', date=D(2020, 1, 1),
                                     description='\n'.join(['a'] * 5000))
        with self.assertRaises(pdf.PdfTooLarge):
            pdf.build_resume_pdf(self.p, pdf.ExportOptions(sections=('achievement',)))

    def test_unticked_oversized_section_does_not_block(self):
        m.Project.objects.filter(pk=self.proj.pk).update(description='x ' * 200000)
        self.assertEqual(self.post({'sections': ['skill']}).status_code, 200)

    def test_normal_profile_still_exports(self):
        self.assertEqual(self.post().status_code, 200)
