"""Changing a public username: rules, cooldown and the 90-day redirect from the old one."""
import datetime

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from portman.models import Profile, UsernameRedirect
from portman.validators import validate_username

from .usernames import is_taken

COOLDOWN = datetime.timedelta(days=30)
REDIRECT_TTL = datetime.timedelta(days=90)


class UsernameChangeError(Exception):
    pass


def validate_change(user, new_username, now=None):
    """Return the normalized new username or raise UsernameChangeError."""
    now = now or timezone.now()
    profile = user.profile
    new = (new_username or '').strip().lower()
    try:
        validate_username(new)
    except ValidationError as exc:
        raise UsernameChangeError(exc.messages[0])
    if new == profile.username:
        raise UsernameChangeError('That is already your username.')
    changed = profile.username_changed_at
    if changed and now < changed + COOLDOWN:
        raise UsernameChangeError('You can change your username once every 30 days.')
    if is_taken(new, ignore_user=user):
        raise UsernameChangeError('This username is already taken.')
    return new


@transaction.atomic
def change_username(user, new_username, now=None):
    """Switch User.username and Profile.username together; the old one redirects for 90 days."""
    now = now or timezone.now()
    new = validate_change(user, new_username, now)
    profile = Profile.objects.select_for_update().get(pk=user.profile.pk)
    old = profile.username
    UsernameRedirect.objects.filter(old_username=new).delete()  # returning to an old name of one's own
    UsernameRedirect.objects.filter(old_username=old).delete()
    UsernameRedirect.objects.create(old_username=old, profile=profile, expires_at=now + REDIRECT_TTL)
    profile.username = new
    profile.username_changed_at = now
    profile.save(update_fields=['username', 'username_changed_at'])
    user.username = new
    user.save(update_fields=['username'])
    user.profile.refresh_from_db()
    return new


def find_redirect(username, now=None):
    """The active redirect for an old username, with its profile and user loaded."""
    now = now or timezone.now()
    return (UsernameRedirect.objects.select_related('profile__user')
            .filter(old_username=username, expires_at__gt=now).first())
