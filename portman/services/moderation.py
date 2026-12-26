"""Admin moderation actions: hide and lock a profile, suspend and unsuspend an account."""
from django.db import transaction

from portman.models import Profile


def hide_profile(profile):
    """Hide the profile and stop the owner from reopening it."""
    Profile.objects.filter(pk=profile.pk).update(visibility='hidden', locked_by_admin=True)


def unlock_profile(profile):
    """The owner may open the profile again (it stays hidden until they do)."""
    Profile.objects.filter(pk=profile.pk).update(locked_by_admin=False)


@transaction.atomic
def suspend_user(user):
    user.is_active = False
    user.save(update_fields=['is_active'])
    Profile.objects.filter(user=user).update(suspended=True)
    user.profile.suspended = True   # keep a cached profile in step


@transaction.atomic
def unsuspend_user(user):
    """Lift the suspension. Activates only a verified account; an unverified one still has to
    verify its email first. Returns True when the account is now active."""
    Profile.objects.filter(user=user).update(suspended=False)
    user.profile.suspended = False
    if not user.profile.email_verified:
        return False
    user.is_active = True
    user.save(update_fields=['is_active'])
    return True
