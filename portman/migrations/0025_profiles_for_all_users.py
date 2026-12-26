import re

from django.db import migrations

# Kept in step with portman.validators by hand: migrations must not import live code.
RESERVED = {
    'admin', 'login', 'logout', 'register', 'api', 'settings', 'dashboard',
    'static', 'media', 'user', 'users', 'about', 'privacy', 'terms', 'help',
    'support', 'portman', 'www', 'report', 'verify', 'password', 'robots',
    'sitemap', 'favicon', 'reset', 'password-reset',
}
USERNAME_MIN, USERNAME_MAX = 3, 30


def _sanitize(base):
    cleaned = re.sub(r'[^a-z0-9]+', '-', (base or '').lower()).strip('-')
    cleaned = cleaned[:USERNAME_MAX].strip('-')
    return cleaned or 'user'


def create_missing_profiles(apps, schema_editor):
    User = apps.get_model('auth', 'User')
    Profile = apps.get_model('portman', 'Profile')
    # Two separate sets: profile names are what must stay unique (the DB constraint);
    # login names only matter so that a new slug does not shadow someone else's login name.
    profile_names = {u.lower() for u in Profile.objects.values_list('username', flat=True)}
    login_names = {u.lower() for u in User.objects.values_list('username', flat=True)}
    for user in User.objects.filter(profile__isnull=True).order_by('pk'):
        root = _sanitize(user.username)
        while len(root) < USERNAME_MIN:
            root += '0'
        if root in RESERVED:
            root = f'{root}-1'[:USERNAME_MAX]
        own = user.username.lower()
        current, n = root, 1
        while (current in profile_names or current in RESERVED
               or (current in login_names and current != own)):
            n += 1
            suffix = f'-{n}'
            current = root[:USERNAME_MAX - len(suffix)].rstrip('-') + suffix
        profile_names.add(current)
        # Accounts that exist and are active predate verification, like 0019 treated them.
        Profile.objects.create(user=user, username=current, email_verified=user.is_active)


class Migration(migrations.Migration):

    dependencies = [
        ('portman', '0024_profile_suspended'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [migrations.RunPython(create_missing_profiles, migrations.RunPython.noop)]
