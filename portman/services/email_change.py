"""Change of account email: signed token sent to the NEW address; switch only on click."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils.crypto import constant_time_compare, salted_hmac
from django.template.loader import render_to_string
from django.urls import reverse

from .verification import VerificationError

SALT = 'portman.email-change'


def _fingerprint(user):
    """Changes whenever the password does, so a password change cancels pending email changes."""
    return salted_hmac(SALT, user.password).hexdigest()[:20]


def make_token(user, new_email):
    return signing.dumps(
        {'uid': user.pk, 'old': user.email.lower(), 'new': new_email.lower(), 'pw': _fingerprint(user)},
        salt=SALT)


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
    if not constant_time_compare(payload.get('pw', ''), _fingerprint(user)):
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
    send_mail(
        'A change of your Portman email was requested',
        render_to_string('registration/email_change_notice.txt', {'user': user, 'new_email': new_email.lower()}),
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )


def apply_change(token):
    """Re-validate the token and switch the email in one transaction. Returns the user."""
    User = get_user_model()
    try:
        with transaction.atomic():
            uid = _peek_uid(token)
            User.objects.select_for_update().filter(pk=uid).first()   # serialise concurrent confirmations
            user, new = read_token(token)
            user.email = new
            user.save(update_fields=['email'])
    except IntegrityError:
        # Two people confirmed the same address at once: the unique index let only one through.
        raise VerificationError('taken')
    return user


def _peek_uid(token):
    try:
        return signing.loads(token, salt=SALT, max_age=settings.EMAIL_VERIFICATION_MAX_AGE).get('uid')
    except signing.BadSignature:
        return None
