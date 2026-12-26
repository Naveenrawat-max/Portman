from django import forms

from .forms_builder import FIELD_CLASS
from .services.github_import import parse_username


class GitHubUsernameForm(forms.Form):
    username = forms.CharField(
        label='GitHub username', max_length=200,
        widget=forms.TextInput(attrs={'class': FIELD_CLASS, 'placeholder': 'octocat'}))

    def clean_username(self):
        username = parse_username(self.cleaned_data['username'])
        if not username:
            raise forms.ValidationError('Enter a GitHub username, for example "octocat".')
        return username
