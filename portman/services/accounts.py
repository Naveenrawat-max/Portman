"""Account lifecycle: sign-up, lookup and deletion."""
from django.contrib.auth import get_user_model
from django.db import models, transaction
from django.utils import timezone

from portman.models import Profile


def find_user(identifier):
    """Find a user by username or email, case-insensitively."""
    User = get_user_model()
    identifier = (identifier or '').strip()
    if not identifier:
        return None
    # Exact spelling first: legacy 'Bob' and 'bob' can both exist.
    by_name = (User.objects.filter(username=identifier).first()
               or User.objects.filter(username__iexact=identifier).order_by('pk').first())
    if by_name:
        return by_name
    # Legacy data may hold duplicate emails: prefer an active, verified account.
    return (
        User.objects.filter(email__iexact=identifier)
        .order_by('-is_active', '-profile__email_verified', 'pk')
        .first()
    )


def email_in_use(email):
    return get_user_model().objects.filter(email__iexact=email).exists()


def is_unverified(user):
    return (not user.is_active) and not user.profile.email_verified and not user.profile.suspended


@transaction.atomic
def create_inactive_account(name, username, email, password):
    """Create an inactive user with a hidden profile; consent is recorded now."""
    User = get_user_model()
    first, _, last = name.strip().partition(' ')
    user = User.objects.create_user(
        username=username, email=email.lower(), password=password,
        first_name=first[:150], last_name=last.strip()[:150], is_active=False)
    # The post_save signal created a profile with a derived username.
    Profile.objects.filter(user=user).update(username=username, consent_at=timezone.now())
    return user


def _files(instance):
    """(storage, name) of every uploaded file on an object and what hangs off it."""
    names = [
        (f.storage, getattr(instance, f.name).name)
        for f in instance._meta.get_fields()
        if isinstance(f, models.FileField) and getattr(instance, f.name)
    ]
    for rel in instance._meta.related_objects:
        if rel.one_to_many and rel.on_delete is models.CASCADE:
            for child in getattr(instance, rel.get_accessor_name()).all():
                names += _files(child)
    return names


@transaction.atomic
def delete_account(user):
    """Delete the user, everything they own, and their uploaded files."""
    profile = Profile.objects.filter(user=user).first()
    files = _files(profile) if profile else []
    user.delete()
    # Only touch storage once the DB delete has really committed.
    def remove_files():
        for storage, name in files:
            storage.delete(name)
    transaction.on_commit(remove_files)
