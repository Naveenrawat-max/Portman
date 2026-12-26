"""Signed, expiring email verification tokens and the verification email."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

SALT = 'portman.email-verification'


class VerificationError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code  # 'expired' or 'invalid'


def make_token(user):
    return signing.dumps({'uid': user.pk, 'email': user.email.lower()}, salt=SALT)


def read_token(token, max_age=None):
    """Return the user a token was issued for, or raise VerificationError."""
    max_age = max_age or settings.EMAIL_VERIFICATION_MAX_AGE
    try:
        payload = signing.loads(token, salt=SALT, max_age=max_age)
    except signing.SignatureExpired:
        raise VerificationError('expired')
    except signing.BadSignature:
        raise VerificationError('invalid')
    user = get_user_model().objects.filter(pk=payload.get('uid')).first()
    # The token is bound to the email it was sent to.
    if user is None or user.email.lower() != payload.get('email'):
        raise VerificationError('invalid')
    return user


def verification_url(user):
    return settings.SITE_URL + reverse('verify_email', args=[make_token(user)])


def send_verification_email(user):
    context = {'user': user, 'url': verification_url(user)}
    send_mail(
        'Verify your Portman email',
        render_to_string('registration/verify_email.txt', context),
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )


@transaction.atomic
def mark_verified(user):
    profile = user.profile
    if not profile.suspended:   # a suspension by an admin must survive verification
        user.is_active = True
        user.save(update_fields=['is_active'])
    profile.email_verified = True
    profile.verified_at = profile.verified_at or timezone.now()
    profile.save(update_fields=['email_verified', 'verified_at'])
