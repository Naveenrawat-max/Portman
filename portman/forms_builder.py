"""Forms for the dashboard profile builder."""
from django import forms
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile

from . import validators as rules
from .models import (
    Achievement, Certification, CustomLink, Education, Language, Profile, Project, Publication, Skill,
    ToolTechnology, WorkExperience)
from .services.images import PROFILE_DIMENSION, process_image

FIELD_CLASS = ('w-full px-3 py-2 text-gray-300 bg-gray-700 rounded-lg focus:outline-none '
               'focus:ring-2 focus:ring-cyan-500 transition-colors duration-300')
CHECK_CLASS = 'h-4 w-4 rounded border-gray-500 text-cyan-500 focus:ring-cyan-500'


def date_widget():
    return forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'})


class OwnedForm(forms.ModelForm):
    """Base form: consistent styling and knowledge of the owning profile (for limits)."""

    def __init__(self, *args, profile=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.profile = profile
        for field in self.fields.values():
            widget = field.widget
            # A checkbox list copies its class to the wrapper and every box, so it gets no sizing.
            if isinstance(widget, forms.CheckboxSelectMultiple):
                css = ''
            else:
                css = CHECK_CLASS if isinstance(widget, forms.CheckboxInput) else FIELD_CLASS
            widget.attrs['class'] = f"{widget.attrs.get('class', '')} {css}".strip()
            if isinstance(field, forms.URLField):
                field.validators.append(rules.validate_http_url)

    range_fields = None   # (start_field, end_field) to enforce "end not before start"

    def clean(self):
        cleaned = super().clean()
        if self.range_fields:
            start_name, end_name = self.range_fields
            try:
                rules.validate_date_range(cleaned.get(start_name), cleaned.get(end_name))
            except ValidationError as exc:
                self.add_error(end_name, exc)
        return cleaned


class WorkExperienceForm(OwnedForm):
    range_fields = ('start_date', 'end_date')

    class Meta:
        model = WorkExperience
        fields = ['position', 'company_name', 'employment_type', 'location', 'start_date',
                  'end_date', 'is_current', 'description']
        labels = {'position': 'Job title', 'is_current': 'I currently work here'}
        widgets = {'start_date': date_widget(), 'end_date': date_widget(),
                   'description': forms.Textarea(attrs={'rows': 3})}

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('is_current'):
            cleaned['end_date'] = None
            self.errors.pop('end_date', None)
        return cleaned


class ProjectForm(OwnedForm):
    range_fields = ('start_date', 'end_date')

    class Meta:
        model = Project
        fields = ['title', 'role', 'description', 'tools_used', 'start_date', 'end_date',
                  'live_url', 'repository_url', 'problem', 'approach', 'outcome', 'video_url', 'featured']
        labels = {'role': 'Your role', 'featured': 'Feature this project (max 3)',
                  'problem': 'The problem', 'approach': 'Your approach', 'outcome': 'The outcome',
                  'video_url': 'Demo video link'}
        help_texts = {'video_url': 'YouTube, Vimeo and Loom videos play on your page. '
                                   'Other links are shown as a link.'}
        widgets = {'start_date': date_widget(), 'end_date': date_widget(),
                   'description': forms.Textarea(attrs={'rows': 3}),
                   'tools_used': forms.Textarea(attrs={'rows': 2}),
                   'problem': forms.Textarea(attrs={'rows': 3}),
                   'approach': forms.Textarea(attrs={'rows': 3}),
                   'outcome': forms.Textarea(attrs={'rows': 3})}

    def clean_featured(self):
        featured = self.cleaned_data['featured']
        if featured and not (self.instance.pk and self.instance.featured):
            others = Project.objects.filter(profile=self.profile, featured=True)
            rules.validate_featured_count(others.exclude(pk=self.instance.pk).count())
        return featured


class EducationForm(OwnedForm):
    range_fields = ('start_date', 'end_date')

    class Meta:
        model = Education
        fields = ['school_name', 'degree', 'field_of_study', 'start_date', 'end_date', 'description']
        labels = {'start_date': 'Start year', 'end_date': 'End year'}
        widgets = {'start_date': forms.NumberInput(attrs={'min': 1950, 'max': 2100}),
                   'end_date': forms.NumberInput(attrs={'min': 1950, 'max': 2100}),
                   'description': forms.Textarea(attrs={'rows': 3})}

    def clean_start_date(self):
        rules.validate_year(self.cleaned_data.get('start_date'))
        return self.cleaned_data.get('start_date')

    def clean_end_date(self):
        rules.validate_year(self.cleaned_data.get('end_date'))
        return self.cleaned_data.get('end_date')


class SkillForm(OwnedForm):
    class Meta:
        model = Skill
        fields = ['name', 'level', 'projects']
        labels = {'projects': 'Projects that show this skill'}
        widgets = {'projects': forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only the owner's projects can be offered or accepted.
        self.fields['projects'].queryset = (
            Project.objects.filter(profile=self.profile) if self.profile else Project.objects.none())


class ToolTechnologyForm(OwnedForm):
    class Meta:
        model = ToolTechnology
        fields = ['name', 'category']


class LanguageForm(OwnedForm):
    class Meta:
        model = Language
        fields = ['name', 'level']
        labels = {'name': 'Language'}


class CertificationForm(OwnedForm):
    class Meta:
        model = Certification
        fields = ['title', 'organization', 'issue_date', 'expiration_date', 'credential_url']
        widgets = {'issue_date': date_widget(), 'expiration_date': date_widget()}

    range_fields = ('issue_date', 'expiration_date')


class PublicationForm(OwnedForm):
    class Meta:
        model = Publication
        fields = ['title', 'description', 'publication_date', 'link']
        widgets = {'publication_date': date_widget(), 'description': forms.Textarea(attrs={'rows': 3})}


class AchievementForm(OwnedForm):
    class Meta:
        model = Achievement
        fields = ['title', 'description', 'date']
        widgets = {'date': date_widget(), 'description': forms.Textarea(attrs={'rows': 3})}


class CustomLinkForm(OwnedForm):
    class Meta:
        model = CustomLink
        fields = ['label', 'url']

    def clean(self):
        cleaned = super().clean()
        if not self.instance.pk and self.profile is not None:
            try:
                rules.validate_link_count(CustomLink.objects.filter(profile=self.profile).count())
            except ValidationError as exc:
                self.add_error(None, exc)
        return cleaned


class ProfileEditForm(OwnedForm):
    full_name = forms.CharField(max_length=100, required=False)

    class Meta:
        model = Profile
        fields = ['full_name', 'profile_picture', 'headline', 'bio', 'years_experience', 'location',
                  'phone_number', 'open_to_work', 'preferred_locations', 'remote_preference',
                  'expected_salary', 'salary_currency', 'show_salary', 'github', 'linkedin', 'website']
        labels = {'phone_number': 'Phone (private, never shown publicly)',
                  'show_salary': 'Show expected salary on my profile',
                  'open_to_work': 'Open to work'}
        widgets = {'bio': forms.Textarea(attrs={'rows': 5, 'maxlength': rules.BIO_MAX}),
                   'headline': forms.TextInput(attrs={'maxlength': rules.HEADLINE_MAX}),
                   'profile_picture': forms.FileInput(attrs={'accept': 'image/jpeg,image/png,image/webp'})}

    def clean_salary_currency(self):
        return (self.cleaned_data.get('salary_currency') or 'USD').upper()

    def clean_profile_picture(self):
        picture = self.cleaned_data.get('profile_picture')
        if isinstance(picture, UploadedFile):
            return process_image(picture, PROFILE_DIMENSION)
        return picture
