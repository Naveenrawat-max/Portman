"""Change of account email: signed token sent to the NEW address; switch only on click."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

from .verification import VerificationError

SALT = 'portman.email-change'


def make_token(user, new_email):
    return signing.dumps(
        {'uid': user.pk, 'old': user.email.lower(), 'new': new_email.lower()}, salt=SALT)


def read_token(token):
    """Return (user, new_email) or raise VerificationError."""
    try:
        payload = signing.loads(token, salt=SALT, max_age=settings.EMAIL_VERIFICATION_MAX_AGE)
    except signing.SignatureExpired:
        raise VerificationError('expired')
    except signing.BadSignature:
        raise VerificationError('invalid')
    User = get_user_model()
    user = User.objects.filter(pk=payload.get('uid')).first()
    # Bound to the address it replaces, so a used or stale link stops working.
    if user is None or user.email.lower() != payload.get('old'):
        raise VerificationError('invalid')
    new = payload['new']
    if User.objects.filter(email__iexact=new).exclude(pk=user.pk).exists():
        raise VerificationError('taken')
    return user, new


def send_change_email(user, new_email):
    url = settings.SITE_URL + reverse('confirm_email_change', args=[make_token(user, new_email)])
    send_mail(
        'Confirm your new Portman email',
        render_to_string('registration/email_change.txt', {'user': user, 'url': url}),
        settings.DEFAULT_FROM_EMAIL,
        [new_email.lower()],
    )


def apply_change(user, new_email):
    user.email = new_email.lower()
    user.save(update_fields=['email'])
