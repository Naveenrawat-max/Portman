from django import forms

from .services.sharing import EXPIRY_CHOICES


class ExpiryForm(forms.Form):
    expiry = forms.ChoiceField(choices=EXPIRY_CHOICES)
    custom_date = forms.DateField(required=False)
