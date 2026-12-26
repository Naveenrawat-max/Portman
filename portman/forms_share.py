from django import forms

from .models import Project, ShareLink
from .services.sharing import EXPIRY_CHOICES


class ExpiryForm(forms.Form):
    expiry = forms.ChoiceField(choices=EXPIRY_CHOICES)
    custom_date = forms.DateField(required=False)


class LinkDetailsForm(forms.Form):
    """Label and project selection of a private link; only the owner's projects are valid."""
    label = forms.CharField(max_length=ShareLink._meta.get_field('label').max_length, required=False)
    projects = forms.ModelMultipleChoiceField(queryset=Project.objects.none(), required=False)

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['projects'].queryset = Project.objects.filter(profile=profile)
