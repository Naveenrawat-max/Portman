"""Safe access to a user's Profile."""
from ..models import Profile
from .usernames import suggest_username


def get_user_profile(user):
    """The user's profile, created on the fly if an old row has none (signal missed it)."""
    try:
        return user.profile
    except Profile.DoesNotExist:
        profile, _ = Profile.objects.get_or_create(
            user=user, defaults={'username': suggest_username(user.username, ignore_user=user)})
        user.profile = profile
        return profile
