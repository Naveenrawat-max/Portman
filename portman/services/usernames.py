"""Helpers for deriving unique, valid public usernames."""
import re

from django.contrib.auth import get_user_model

from portman.validators import RESERVED_USERNAMES, USERNAME_MAX, USERNAME_MIN


def _sanitize(base):
    cleaned = re.sub(r'[^a-z0-9]+', '-', (base or '').lower()).strip('-')
    cleaned = cleaned[:USERNAME_MAX].strip('-')
    return cleaned or 'user'


def is_taken(username, ignore_user=None):
    from portman.models import Profile
    User = get_user_model()
    users = User.objects.filter(username__iexact=username)
    if ignore_user is not None:
        users = users.exclude(pk=ignore_user.pk)
    return (Profile.objects.filter(username=username).exists() or users.exists()
            or _held_by_redirect(username, ignore_user))


def _held_by_redirect(username, ignore_user):
    """An old username stays reserved for its former owner while the redirect is active."""
    from django.utils import timezone

    from portman.models import UsernameRedirect
    held = UsernameRedirect.objects.filter(old_username=username, expires_at__gt=timezone.now())
    if ignore_user is not None:
        held = held.exclude(profile__user=ignore_user)
    return held.exists()


def suggest_username(base, ignore_user=None):
    """Return a valid username derived from ``base`` that nobody uses yet."""
    candidate = _sanitize(base)
    while len(candidate) < USERNAME_MIN:
        candidate += '0'
    if candidate in RESERVED_USERNAMES:
        candidate = f'{candidate}-1'[:USERNAME_MAX]
    root, n, current = candidate, 1, candidate
    while is_taken(current, ignore_user) or current in RESERVED_USERNAMES:
        n += 1
        suffix = f'-{n}'
        current = root[:USERNAME_MAX - len(suffix)].rstrip('-') + suffix
    return current
