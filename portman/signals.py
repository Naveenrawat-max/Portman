from django.contrib.auth.models import User
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Profile, ProjectImage
from .services.usernames import suggest_username


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """Every user gets a profile (e.g. superusers made with createsuperuser)."""
    if created and not kwargs.get('raw'):   # loaddata brings its own profile
        # An account created active (createsuperuser, admin) needs no email verification.
        Profile.objects.get_or_create(
            user=instance, defaults={'username': suggest_username(instance.username, ignore_user=instance),
                                     'email_verified': instance.is_active})


@receiver(post_delete, sender=ProjectImage)
def delete_project_image_file(sender, instance, **kwargs):
    """Remove the stored file when an image row goes away (also on project cascade)."""
    if instance.image:
        storage, name = instance.image.storage, instance.image.name
        # Only after the transaction commits: a rollback must not leave a row without its file.
        transaction.on_commit(lambda: storage.delete(name))
