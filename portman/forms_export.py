"""Validates the resume export form and turns it into ExportOptions."""
import re

from django import forms

from .services.pdf import SECTION_KEYS, ExportOptions

TEMPLATE_CHOICES = [('classic', 'Classic (one column, ATS friendly)'),
                    ('modern', 'Modern (two columns)'),
                    ('compact', 'Compact (tight spacing, shorter)')]
SIZE_CHOICES = [('a4', 'A4'), ('letter', 'US Letter')]


class ExportForm(forms.Form):
    template = forms.ChoiceField(choices=TEMPLATE_CHOICES, initial='classic')
    page_size = forms.ChoiceField(choices=SIZE_CHOICES, initial='a4')
    sections = forms.MultipleChoiceField(choices=[(k, k) for k in SECTION_KEYS], required=False)
    listed = forms.MultipleChoiceField(choices=[(k, k) for k in SECTION_KEYS], required=False)
    include_email = forms.BooleanField(required=False)
    include_phone = forms.BooleanField(required=False)
    include_photo = forms.BooleanField(required=False)

    def options(self, post):
        """ExportOptions from validated data. `listed` sections filter entries to the ticked ids."""
        data = self.cleaned_data
        entries = {}
        for key in data['listed']:
            ids = set()
            for raw in post.getlist(f'entry_{key}'):
                if re.fullmatch(r'[0-9]{1,12}', raw):
                    ids.add(int(raw))
            entries[key] = ids   # foreign ids never match: items come from the owner's profile
        return ExportOptions(
            template=data['template'], page_size=data['page_size'], sections=tuple(data['sections']),
            entries=entries, include_email=data['include_email'], include_phone=data['include_phone'],
            include_photo=data['include_photo'])
