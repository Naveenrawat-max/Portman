"""Layout regressions found by rendering a fully filled profile: long links in the Modern
sidebar must stay inside it, and Compact must keep readable text."""
import datetime
import io

from django.contrib.auth.models import User
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase
from pypdf import PdfReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from portman import models as m
from portman.services import pdf

from .helpers import PASSWORD as PW

D = datetime.date
SIDEBAR_RIGHT_PT = (1.5 + 5.4) * 28.3465   # right edge of the Modern sidebar frame
FONT = 'DejaVuSansForTest'
pdfmetrics.registerFont(TTFont(FONT, pdf.os.path.join(pdf.FONT_DIR, 'DejaVuSans.ttf')))


def text_runs(data):
    """[(x, font_size_pt, text)] for every text run in the PDF."""
    runs = []

    def visit(text, cm, tm, font_dict, font_size):
        if text.strip():
            scale = abs(tm[0]) or 1
            runs.append((tm[4] * (cm[0] or 1) + cm[4], font_size * scale * (abs(cm[0]) or 1), text))
    for page in PdfReader(io.BytesIO(data)).pages:
        page.extract_text(visitor_text=visit)
    return runs


class SoftWrapFilter(SimpleTestCase):
    def render(self, value, width):
        return Template('{% load pdf_extras %}{{ v|softwrap:w }}').render(Context({'v': value, 'w': width}))

    def test_breaks_long_words_and_keeps_all_characters(self):
        url = 'https://example.com/' + 'a' * 70
        out = self.render(url, 28)
        self.assertEqual(out.replace('<br/>', ''), url)
        for line in out.split('<br/>'):
            self.assertLessEqual(len(line), 28)

    def test_escapes_html(self):
        out = self.render('<script>alert(1)</script>' * 3, 10)
        self.assertNotIn('<script>', out)
        self.assertIn('&lt;script&gt;', out.replace('<br/>', ''))

    def test_no_width_means_no_change(self):
        self.assertEqual(self.render('https://example.com/x', ''), 'https://example.com/x')


class FullProfileLayout(TestCase):
    def setUp(self):
        user = User.objects.create_user('full-sample', 'f@example.com', PW, first_name='Alexandra',
                                        last_name='Vandenberghe-Okonkwo')
        p = self.p = user.profile
        p.headline = 'Senior full-stack engineer'
        p.bio = 'Engineer with nine years of experience. ' * 3
        p.website = 'https://www.alexandra-vandenberghe-okonkwo-portfolio.example.com/'
        p.linkedin = 'https://www.linkedin.com/in/alexandra-vandenberghe-okonkwo-1234567890/'
        p.github = 'https://github.com/alexandra-vandenberghe-okonkwo'
        p.save()
        for i in range(3):
            m.CustomLink.objects.create(
                profile=p, label=f'Link {i}', url=f'https://example.com/some/very/long/custom/link/path/{i}/index.html')
        for i in range(5):
            m.WorkExperience.objects.create(profile=p, company_name=f'Co {i}', position='Engineer',
                                            start_date=D(2015 + i, 1, 1), end_date=D(2016 + i, 1, 1),
                                            description='Built and operated services. ' * 6)
        for i in range(4):
            m.Project.objects.create(profile=p, title=f'Project {i}', description='A product. ' * 8,
                                     tools_used='Python, Django', start_date=D(2020, 1, 1))
        for i in range(8):
            m.Skill.objects.create(profile=p, name=f'Skill {i}', level='Expert')

    def build(self, template):
        return pdf.build_resume_pdf(self.p, pdf.ExportOptions(template=template))

    def test_modern_sidebar_text_stays_inside_the_sidebar(self):
        for x, size, text in text_runs(self.build('modern')):
            if x < SIDEBAR_RIGHT_PT - 10:   # a run that starts in the sidebar column
                est_width = max(pdfmetrics.stringWidth(line, FONT, size) for line in text.split('\n'))
                self.assertLessEqual(x + est_width, SIDEBAR_RIGHT_PT + 2, f'{text!r} spills out of the sidebar')

    def test_modern_keeps_every_link_character(self):
        data = self.build('modern')
        text = ''.join(PdfReader(io.BytesIO(data)).pages[0].extract_text().split())
        self.assertIn('alexandra-vandenberghe-okonkwo-1234567890', text)
        self.assertIn('some/very/long/custom/link/path/0/index.html', text)

    def test_compact_text_is_readable(self):
        runs = text_runs(self.build('compact'))
        sizes = [size for _, size, _ in runs]
        body = [size for _, size, text in runs if size < 10 and '/full-sample/' not in text]
        self.assertTrue(body)
        self.assertGreaterEqual(min(body), 8.0)    # body text is never under 8 pt, even if it needs two pages
        self.assertGreaterEqual(min(sizes), 7.5)   # the footer URL stays legible too

    def test_classic_and_modern_body_text_is_readable(self):
        for template in ('classic', 'modern'):
            body = [size for _, size, text in text_runs(self.build(template)) if '/full-sample/' not in text]
            self.assertGreaterEqual(min(body), 9.0, template)
