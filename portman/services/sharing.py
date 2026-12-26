"""Share-link rules: expiry choices, creation and constant-time key matching."""
import datetime
import hmac

from django.db import transaction
from django.utils import timezone

from ..models import ShareLink

MAX_ACTIVE_LINKS = 20
MAX_CUSTOM_EXPIRY = datetime.timedelta(days=5 * 365)
PRESETS = {
    '24h': datetime.timedelta(hours=24),
    '7d': datetime.timedelta(days=7),
    '30d': datetime.timedelta(days=30),
}
EXPIRY_CHOICES = [('24h', '24 hours'), ('7d', '7 days'), ('30d', '30 days'),
                  ('custom', 'Custom date'), ('never', 'Never')]


def expiry_from_choice(choice, custom_date, now):
    """Return the expiry datetime (None = never) for a form choice; ValueError if invalid."""
    if choice == 'never':
        return None
    if choice in PRESETS:
        return now + PRESETS[choice]
    if choice == 'custom':
        if custom_date is None:
            raise ValueError('Pick a date.')
        if custom_date <= timezone.localdate(now):
            raise ValueError('The date must be in the future.')
        if custom_date > timezone.localdate(now) + MAX_CUSTOM_EXPIRY:
            raise ValueError('Choose a date within the next 5 years, or pick Never.')
        # Last second of the day = next local midnight minus 1s; subtracting on an aware value
        # (UTC arithmetic) is correct even when a DST change falls around midnight.
        next_midnight = datetime.datetime.combine(custom_date + datetime.timedelta(days=1), datetime.time.min)
        return timezone.make_aware(next_midnight, timezone.get_current_timezone()) - datetime.timedelta(seconds=1)
    raise ValueError('Unknown expiry choice.')


def active_count(profile):
    return profile.share_links.filter(active=True).count()


def create_link(profile, expires_at, label='', projects=()):
    with transaction.atomic():
        link = ShareLink.objects.create(profile=profile, expires_at=expires_at, label=label)
        if projects:
            link.projects.set(projects)
    return link


def update_details(link, label, projects):
    """Rename a link and replace its project selection (empty = every project)."""
    with transaction.atomic():
        link.label = label
        link.save(update_fields=['label'])
        link.projects.set(projects)


def selected_project_ids(link):
    """Ids a tailored link is limited to, or None when it shows every project.

    One query on an active link: if the link was turned off meanwhile (its last project was
    deleted), the answer is "no projects", never "all of them".
    """
    ids = list(ShareLink.objects.filter(pk=link.pk, active=True).values_list('projects__pk', flat=True))
    return None if ids == [None] else set(ids)


def match_key(profile, supplied):
    """The profile's link whose key equals `supplied`, compared in constant time."""
    if not supplied:
        return None
    candidate = supplied.encode('utf-8')
    found = None
    for link in profile.share_links.filter(active=True):  # compare every link: no early exit
        if hmac.compare_digest(link.key.encode('utf-8'), candidate):
            found = link
    return found
