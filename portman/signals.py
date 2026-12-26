from django.contrib.auth.models import User
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Profile, ProjectImage
from .services.usernames import suggest_username


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """Every user gets a profile (e.g. superusers made with createsuperuser)."""
    if created:
        Profile.objects.get_or_create(
            user=instance, defaults={'username': suggest_username(instance.username, ignore_user=instance)})


@receiver(post_delete, sender=ProjectImage)
def delete_project_image_file(sender, instance, **kwargs):
    """Remove the stored file when an image row goes away (also on project cascade)."""
    if instance.image:
        instance.image.storage.delete(instance.image.name)
