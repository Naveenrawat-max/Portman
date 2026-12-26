from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Profile
from .services.usernames import suggest_username


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """Every user gets a profile (e.g. superusers made with createsuperuser)."""
    if created:
        Profile.objects.get_or_create(
            user=instance, defaults={'username': suggest_username(instance.username, ignore_user=instance)})
