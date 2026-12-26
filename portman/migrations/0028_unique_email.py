from django.db import migrations
from django.db.models import Count
from django.db.models.functions import Upper

INDEX = 'auth_user_email_ci_uniq'


def refuse_duplicate_emails(apps, schema_editor):
    """Stop with a clear message if two accounts share an address. Counts only: no addresses
    are printed, and nothing is changed, because which account owns an address is a human call."""
    User = apps.get_model('auth', 'User')
    groups = (User.objects.exclude(email='').annotate(norm=Upper('email'))
              .values('norm').annotate(n=Count('pk')).filter(n__gt=1))
    shared = list(groups.values_list('n', flat=True))
    if shared:
        raise RuntimeError(
            f'Cannot make emails unique: {len(shared)} email address(es) are used by more than '
            f'one account ({sum(shared)} accounts in total). Merge or delete the duplicate '
            'accounts in the admin (find them by searching the same address, ignoring case), '
            'then run migrate again.')


# UPPER() because that is what the ORM emits for email__iexact on PostgreSQL, so the same
# index also serves the sign-in, sign-up and email-change lookups. Works on SQLite too.
CREATE = f"CREATE UNIQUE INDEX {INDEX} ON auth_user (UPPER(email)) WHERE email <> ''"
DROP = f'DROP INDEX {INDEX}'


class Migration(migrations.Migration):

    dependencies = [
        ('portman', '0027_suspend_legacy_inactive'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [
        migrations.RunPython(refuse_duplicate_emails, migrations.RunPython.noop),
        migrations.RunSQL(CREATE, DROP),
    ]
