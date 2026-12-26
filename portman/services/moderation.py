"""Admin moderation actions: hide and lock a profile, suspend and unsuspend an account."""
from portman.models import Profile


def hide_profile(profile):
    """Hide the profile and stop the owner from reopening it."""
    Profile.objects.filter(pk=profile.pk).update(visibility='hidden', locked_by_admin=True)


def unlock_profile(profile):
    """The owner may open the profile again (it stays hidden until they do)."""
    Profile.objects.filter(pk=profile.pk).update(locked_by_admin=False)


def suspend_user(user):
    user.is_active = False
    user.save(update_fields=['is_active'])


def unsuspend_user(user):
    """Reactivate, but never activate an account that has not verified its email."""
    if not user.profile.email_verified:
        return False
    user.is_active = True
    user.save(update_fields=['is_active'])
    return True
