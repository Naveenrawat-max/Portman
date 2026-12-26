from django import forms
from .models import (Education, Profile, WorkExperience, Skill, Certification, Project, Achievement, Publication, ToolTechnology)
from django.contrib.auth.models import User
from django.contrib.auth import authenticate
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password

from .services.accounts import email_in_use, find_user, is_unverified
from .services.usernames import is_taken
from .validators import validate_username

# --- User Dashboard ---

from django import forms
from .models import Profile

class ProfileForm(forms.ModelForm):
    full_name = forms.CharField(
        max_length=100, 
        required=False, 
        widget=forms.TextInput(attrs={'placeholder': 'Enter your full name'})
    )

    class Meta:
        model = Profile
        fields = [
            'bio', 'profile_picture', 
            'phone_number', 'location', 'github', 'linkedin', 'website'
        ]
        widgets = {
            
            'bio': forms.Textarea(attrs={'placeholder': 'Tell us about yourself...', 'rows': 4}),
            'phone_number': forms.TextInput(attrs={'placeholder': '+1 (123) 456-7890'}),
            'location': forms.TextInput(attrs={'placeholder': 'City, Country'}),
            'github': forms.URLInput(attrs={'placeholder': 'https://github.com/username'}),
            'linkedin': forms.URLInput(attrs={'placeholder': 'https://linkedin.com/in/username'}),
            'website': forms.URLInput(attrs={'placeholder': 'https://yourportfolio.com'}),
        }

    def clean_full_name(self):
        full_name = self.cleaned_data.get('full_name')
        if full_name:
            # Optional: Add any specific validation for full name
            return full_name
        return None

# --- Registration Form ---
INPUT_CLASS = ('flex-1 px-2 py-2 bg-gradient-to-r from-gray-300 to-gray-100 text-gray-900 '
               'placeholder-gray-600 border-2 border-black rounded-lg focus:outline-none '
               'focus:ring-2 focus:ring-cyan-500 focus:border-transparent')


class SignUpForm(forms.Form):
    name = forms.CharField(max_length=100, widget=forms.TextInput(
        attrs={'class': INPUT_CLASS, 'placeholder': 'Your full name', 'autocomplete': 'name'}))
    username = forms.CharField(max_length=30, widget=forms.TextInput(
        attrs={'class': INPUT_CLASS, 'placeholder': 'your-name', 'autocomplete': 'username'}),
        help_text='Your public URL: 3-30 lowercase letters, numbers or hyphens.')
    email = forms.EmailField(widget=forms.EmailInput(
        attrs={'class': INPUT_CLASS, 'placeholder': 'your@email.com', 'autocomplete': 'email'}),
        help_text='Used only to sign in and verify your account. It is never shown publicly.')
    password1 = forms.CharField(label='Password', strip=False, widget=forms.PasswordInput(
        attrs={'class': INPUT_CLASS, 'autocomplete': 'new-password'}))
    password2 = forms.CharField(label='Confirm password', strip=False, widget=forms.PasswordInput(
        attrs={'class': INPUT_CLASS, 'autocomplete': 'new-password'}))
    accept_terms = forms.BooleanField(
        error_messages={'required': 'You must accept the Terms and Privacy Policy.'})

    def clean_username(self):
        username = self.cleaned_data['username'].strip().lower()
        validate_username(username)
        if is_taken(username):
            raise forms.ValidationError('This username is already taken.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if email_in_use(email):
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get('password1'), cleaned.get('password2')
        if p1 and p2 and p1 != p2:
            self.add_error('password2', 'The two passwords do not match.')
        elif p1:
            candidate = User(username=cleaned.get('username', ''), email=cleaned.get('email', ''),
                             first_name=cleaned.get('name', ''))
            try:
                validate_password(p1, candidate)
            except forms.ValidationError as exc:
                self.add_error('password1', exc)
        return cleaned


class LoginForm(AuthenticationForm):
    """Sign in with username or email; unverified accounts get a clear message."""
    username = forms.CharField(label='Username or email', widget=forms.TextInput(
        attrs={'class': INPUT_CLASS, 'autofocus': True, 'autocomplete': 'username'}))
    password = forms.CharField(strip=False, widget=forms.PasswordInput(
        attrs={'class': INPUT_CLASS, 'autocomplete': 'current-password'}))

    def clean(self):
        identifier = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')
        if identifier and password:
            user = find_user(identifier)
            if user and user.check_password(password) and is_unverified(user):
                raise forms.ValidationError(
                    'Please verify your email first. Check your inbox for the link, '
                    'or request a new one.', code='unverified')
            self.user_cache = authenticate(
                self.request, username=user.username if user else identifier, password=password)
            if self.user_cache is None:
                raise self.get_invalid_login_error()
            self.confirm_login_allowed(self.user_cache)
        return self.cleaned_data


class ResendVerificationForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(
        attrs={'class': INPUT_CLASS, 'placeholder': 'your@email.com'}))


class DeleteAccountForm(forms.Form):
    password = forms.CharField(strip=False, widget=forms.PasswordInput(
        attrs={'class': INPUT_CLASS, 'autocomplete': 'current-password'}))

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_password(self):
        password = self.cleaned_data['password']
        if not self.user.check_password(password):
            raise forms.ValidationError('Incorrect password.')
        return password


# ---Contact Info---
class ContactInfoForm(forms.ModelForm):
    email = forms.EmailField(required=True)  # Add this for email support

    class Meta:
        model = Profile
        fields = ['phone_number', 'location']

    def save(self, commit=True):
        profile = super().save(commit=False)
        profile.user.email = self.cleaned_data['email']  # Update email
        if commit:
            profile.user.save()
            profile.save()
        return profile


# ---Password Storing---
class PasswordForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['password']
        widgets = {
            'password': forms.PasswordInput(attrs={'class': 'form-input'}),
        }
    pass


# ---Project's Form ---
class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ['title', 'description', 'tools_used', 'start_date', 'end_date', 'repository_url','live_url']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-input'}),
            'description': forms.Textarea(attrs={'rows': 3, 'class': 'form-input'}),
            'tools_used': forms.TextInput(attrs={'class': 'form-input'}),
            'start_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
            'end_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
            'repository_url': forms.URLInput(attrs={'class': 'form-input'}),
            'live_url': forms.URLInput(attrs={'class': 'form-input'}),
        }

class EducatonForm(forms.ModelForm):
    class Meta:
        model = Education
        fields = ['school_name', 'degree', 'start_date', 'end_date', 'description']
        widgets ={
            'school_name': forms.TextInput(attrs={'class': 'form-input'}),
            'degree': forms.TextInput(attrs={'class': 'form-input'}),
            'start_date' : forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
            'end_date' : forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
            'description' : forms.Textarea(attrs={'rows': 3, 'class': 'form-input'})
        }

class WorkExperienceForm(forms.ModelForm):
    class Meta:
        model = WorkExperience
        fields = ['company_name', 'position', 'start_date', 'end_date', 'description']
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
            'end_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
            'description': forms.Textarea(attrs={'rows': 3, 'class': 'form-input'}),
        }

class SkillForm(forms.ModelForm):
    class Meta:
        model = Skill
        fields = ['name', 'level']
        widgets = {
            'level': forms.Select(attrs={'class': 'form-select'}),
            'name': forms.TextInput(attrs={'class': 'form-input'}),
        }

class CertificationForm(forms.ModelForm):
    class Meta:
        model = Certification
        fields = ['title', 'organization', 'issue_date', 'expiration_date', 'credential_url']
        widgets = {
            'issue_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
            'expiration_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
            'credential_url': forms.URLInput(attrs={'class': 'form-input'}),
        }

class AchievementForm(forms.ModelForm):
    class Meta:
        model = Achievement
        fields = ['title', 'description', 'date']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
            'description': forms.Textarea(attrs={'rows': 3, 'class': 'form-input'}),
        }

class PublicationForm(forms.ModelForm):
    class Meta:
        model = Publication
        fields = ['title', 'description', 'publication_date', 'link']
        widgets = {
            'publication_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
            'description': forms.Textarea(attrs={'rows': 3, 'class': 'form-input'}),
            'link': forms.URLInput(attrs={'class': 'form-input'}),
        }

class ToolTechnologyForm(forms.ModelForm):
    class Meta:
        model = ToolTechnology
        fields = ['name', 'category']
        widgets = {
            'category': forms.Select(attrs={'class': 'form-select'}),
            'name': forms.TextInput(attrs={'class': 'form-input'}),
        }

