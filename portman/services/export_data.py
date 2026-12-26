"""Everything one user owns, as plain JSON-serialisable data.

Left out on purpose: the password hash, share-link keys, visitor hashes, and
reports other people filed about the profile.
"""
from django.db import models

from portman.models import DailyViewCount, ShareLink, UsernameRedirect
from portman.sections import SECTIONS

SKIP_FIELDS = {'id', 'password', 'key', 'visitor_hash'}


def _value(instance, field):
    value = getattr(instance, field.name)
    if isinstance(field, models.FileField):
        return value.name if value else None
    return value


def serialize(instance):
    """Concrete non-relational fields only; files appear as their stored name."""
    return {f.name: _value(instance, f) for f in instance._meta.concrete_fields
            if not f.is_relation and f.name not in SKIP_FIELDS}


def _project_entry(project):
    entry = serialize(project)
    entry['images'] = [serialize(i) for i in project.images.all()]
    return entry


def build(user):
    profile = user.profile
    data = {
        'account': {'username': user.username, 'email': user.email, 'first_name': user.first_name,
                    'last_name': user.last_name, 'date_joined': user.date_joined},
        'profile': serialize(profile),
    }
    for section in SECTIONS:
        items = section.items(profile)
        data[section.key] = [_project_entry(i) if section.key == 'project' else serialize(i)
                             for i in items]
    data['share_links'] = [serialize(s) for s in ShareLink.objects.filter(profile=profile)]
    data['daily_view_counts'] = [serialize(c) for c in DailyViewCount.objects.filter(profile=profile)]
    data['old_usernames'] = [serialize(r) for r in UsernameRedirect.objects.filter(profile=profile)]
    return data
