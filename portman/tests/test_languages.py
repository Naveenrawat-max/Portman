from django.urls import reverse

from portman import models as m

from .test_pdf_export import PdfBase, text_of


class LanguageSectionTests(PdfBase):
    def add(self, **data):
        return self.client.post(reverse('add_language'), data or {'name': 'Hindi', 'level': 'native'})

    def test_add_edit_delete_from_dashboard(self):
        self.assertEqual(self.add().status_code, 302)
        lang = self.p.languages.get()
        r = self.client.get(reverse('dashboard'))
        self.assertContains(r, 'id="section-language"')
        self.assertContains(r, 'Hindi')
        self.assertContains(r, 'Native')
        self.client.post(reverse('edit_language', args=[lang.pk]), {'name': 'Hindi', 'level': 'fluent'})
        lang.refresh_from_db()
        self.assertEqual(lang.level, 'fluent')
        self.client.post(reverse('delete_language', args=[lang.pk]))
        self.assertFalse(self.p.languages.exists())

    def test_invalid_level_rejected(self):
        self.assertEqual(self.add(name='Hindi', level='expert').status_code, 200)
        self.assertFalse(m.Language.objects.exists())

    def test_cap_of_20(self):
        for n in range(20):
            m.Language.objects.create(profile=self.p, name=f'L{n}', level='basic', position=n)
        self.assertEqual(self.add().status_code, 200)
        self.assertEqual(self.p.languages.count(), 20)

    def test_other_users_item_is_404(self):
        lang = m.Language.objects.create(profile=self.other.profile, name='Latin', level='basic')
        for name in ('edit_language', 'delete_language'):
            self.assertEqual(self.client.post(reverse(name, args=[lang.pk])).status_code, 404)

    def test_public_page(self):
        m.Language.objects.create(profile=self.p, name='Hindi', level='native')
        self.p.visibility = 'open'
        self.p.save()
        self.client.logout()
        r = self.client.get(f'/{self.p.username}/')
        self.assertContains(r, 'id="languages"')
        self.assertContains(r, 'Hindi')
        self.assertContains(r, '(Native)')

    def test_pdf_all_templates(self):
        m.Language.objects.create(profile=self.p, name='Portuguese', level='fluent')
        for tpl in ('classic', 'modern', 'compact'):
            with self.subTest(tpl=tpl):
                r = self.post({'template': tpl, 'sections': ['language']})
                self.assertIn('Portuguese (Fluent)', text_of(r))

    def test_modern_puts_languages_in_sidebar(self):
        from portman.services import pdf
        m.Language.objects.create(profile=self.p, name='Portuguese', level='fluent')
        context = pdf.build_context(self.p, pdf.ExportOptions(template='modern'))
        self.assertIn('language', [s[0] for s in context['sidebar_sections']])
