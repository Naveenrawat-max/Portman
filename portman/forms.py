from django import forms
from .models import Profile, Report
from django.contrib.auth.models import User
from django.contrib.auth import authenticate
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.contrib.auth.password_validation import validate_password

from .services import username_change
from .services.accounts import email_in_use, find_user, is_unverified
from .services.usernames import is_taken
from .validators import validate_username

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


class ReportForm(forms.Form):
    reason = forms.ChoiceField(choices=Report.REASON_CHOICES)
    details = forms.CharField(max_length=Report.DETAILS_MAX, required=False, strip=True)

    def save(self, profile):
        return Report.objects.create(profile=profile, **self.cleaned_data)


# --- Account settings ---
class AccountPasswordForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ('old_password', 'new_password1', 'new_password2'):
            self.fields[name].widget.attrs['class'] = INPUT_CLASS
        self.fields['old_password'].widget.attrs.pop('autofocus', None)


class _PasswordConfirmedForm(forms.Form):
    password = forms.CharField(label='Current password', strip=False, widget=forms.PasswordInput(
        attrs={'class': INPUT_CLASS, 'autocomplete': 'current-password'}))

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_password(self):
        password = self.cleaned_data['password']
        if not self.user.check_password(password):
            raise forms.ValidationError('Incorrect password.')
        return password


class EmailChangeForm(_PasswordConfirmedForm):
    email = forms.EmailField(label='New email', widget=forms.EmailInput(
        attrs={'class': INPUT_CLASS, 'autocomplete': 'email'}),
        help_text='We send a confirmation link to this address. Your email changes after you click it.')

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if email == self.user.email.lower():
            raise forms.ValidationError('That is already your email.')
        if email_in_use(email):
            raise forms.ValidationError('An account with this email already exists.')
        return email


class UsernameChangeForm(_PasswordConfirmedForm):
    username = forms.CharField(label='New username', max_length=30, widget=forms.TextInput(
        attrs={'class': INPUT_CLASS, 'autocomplete': 'off'}),
        help_text='3-30 lowercase letters, numbers or hyphens. Once every 30 days; '
                  'your old link keeps redirecting for 90 days.')

    def clean_username(self):
        try:
            return username_change.validate_change(self.user, self.cleaned_data['username'])
        except username_change.UsernameChangeError as exc:
            raise forms.ValidationError(str(exc))
