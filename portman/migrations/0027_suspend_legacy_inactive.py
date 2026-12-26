from django.db import migrations


def suspend_legacy_inactive(apps, schema_editor):
    """Accounts that were deactivated before verification existed look like "unverified new
    sign-ups" and could reactivate themselves through the resend link. Sign-up always records
    consent_at, so inactive + unverified + no consent marks a legacy deactivation: suspend it."""
    Profile = apps.get_model('portman', 'Profile')
    Profile.objects.filter(
        user__is_active=False, email_verified=False, consent_at__isnull=True, suspended=False,
    ).update(suspended=True)


class Migration(migrations.Migration):

    dependencies = [('portman', '0026_text_length_caps')]

    operations = [migrations.RunPython(suspend_legacy_inactive, migrations.RunPython.noop)]
