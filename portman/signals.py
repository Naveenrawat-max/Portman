from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.signals import request_finished
from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_delete
from django.dispatch import receiver

from . import health
from .models import (
    Certification, CustomLink, LinkPreview, Profile, Project, ProjectImage, Publication, ShareLink, Skill)
from .services import link_previews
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


@receiver(post_delete, sender=LinkPreview)
def delete_link_preview_file(sender, instance, **kwargs):
    if instance.image:
        storage, name = instance.image.storage, instance.image.name
        transaction.on_commit(lambda: storage.delete(name))


@receiver(post_save, sender=Profile)
@receiver(post_save, sender=Project)
@receiver(post_save, sender=CustomLink)
@receiver(post_save, sender=Certification)
@receiver(post_save, sender=Publication)
def queue_link_previews(sender, instance, created, raw=False, update_fields=None, **kwargs):
    """A saved URL gets a pending preview row now and is fetched in the background after commit."""
    if not raw:
        link_previews.on_saved(instance, update_fields)


@receiver(m2m_changed, sender=Skill.projects.through)
@receiver(m2m_changed, sender=ShareLink.projects.through)
def same_profile_projects_only(sender, instance, action, model, pk_set, **kwargs):
    """A skill or share link may only point at its own profile's projects (from either side)."""
    if action == 'pre_add' and model.objects.filter(pk__in=pk_set).exclude(profile_id=instance.profile_id).exists():
        raise ValidationError("Only your own projects can be picked.", code='foreign_project')


@receiver(pre_delete, sender=Project)
def remember_tailored_links(sender, instance, **kwargs):
    instance._tailored_link_ids = list(instance.share_links.values_list('pk', flat=True))


@receiver(post_delete, sender=Project)
def turn_off_emptied_links(sender, instance, **kwargs):
    """No selection means "all projects", so a link that lost its last one is turned off instead."""
    ids = getattr(instance, '_tailored_link_ids', None)
    if ids:
        ShareLink.objects.filter(pk__in=ids, projects__isnull=True).update(active=False)


@receiver(request_finished)
def maintain_link_previews(sender, **kwargs):
    """Hourly at most: refresh stale previews and purge unused ones, in the background pool."""
    if not health.is_health_request():   # it queries the database
        link_previews.maybe_maintain()
