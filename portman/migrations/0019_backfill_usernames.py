import re

from django.db import migrations

RESERVED = {
    'admin', 'login', 'logout', 'register', 'api', 'settings', 'dashboard',
    'static', 'media', 'user', 'users', 'about', 'privacy', 'terms', 'help',
    'support', 'portman', 'www', 'report', 'verify', 'password', 'robots',
    'sitemap', 'favicon',
}


def _candidate(base):
    value = re.sub(r'[^a-z0-9]+', '-', (base or '').lower()).strip('-')[:30].strip('-') or 'user'
    while len(value) < 3:
        value += '0'
    return f'{value}-1' if value in RESERVED else value


def backfill(apps, schema_editor):
    Profile = apps.get_model('portman', 'Profile')
    used = set(Profile.objects.exclude(username__isnull=True).values_list('username', flat=True))
    for profile in Profile.objects.filter(username__isnull=True).select_related('user'):
        root = _candidate(profile.user.username)
        name, n = root, 1
        while name in used or name in RESERVED:
            n += 1
            suffix = f'-{n}'
            name = root[:30 - len(suffix)].rstrip('-') + suffix
        used.add(name)
        # Existing accounts predate verification: keep them able to sign in.
        profile.username = name
        profile.email_verified = profile.user.is_active
        profile.save(update_fields=['username', 'email_verified'])


class Migration(migrations.Migration):

    dependencies = [('portman', '0018_accounts_foundation')]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
