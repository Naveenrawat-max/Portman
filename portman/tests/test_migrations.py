"""Run the real migrations from 0017 to the latest over awkward legacy data."""
import datetime

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

OLD = [('portman', '0017_profile_appwrite_user_id')]
D = datetime.date


def migrate_to(targets):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(targets)
    executor.loader.build_graph()
    return executor


def latest_targets():
    executor = MigrationExecutor(connection)
    return [n for n in executor.loader.graph.leaf_nodes() if n[0] in ('portman', 'auth')]


class LegacyUpgradeTests(TransactionTestCase):
    """Schema and data as they were at 0017 (before accounts), migrated to today."""

    def setUp(self):
        executor = migrate_to(OLD)
        self.old_apps = executor.loader.project_state(OLD).apps

    def tearDown(self):
        migrate_to(latest_targets())

    def user(self, username, email, active=True, with_profile=True):
        User = self.old_apps.get_model('auth', 'User')
        Profile = self.old_apps.get_model('portman', 'Profile')
        user = User.objects.create(username=username, email=email, is_active=active,
                                   password='unusable')
        if with_profile:
            Profile.objects.create(user=user)
        return user

    def upgrade(self):
        migrate_to(latest_targets())
        from django.apps import apps
        return apps.get_model('auth', 'User'), apps.get_model('portman', 'Profile')

    def build_legacy_rows(self):
        self.active = self.user('Alice', 'alice@example.com')
        self.inactive = self.user('Dormant', 'dormant@example.com', active=False)
        self.no_profile = self.user('NoProfile', 'noprofile@example.com', with_profile=False)
        self.inactive_no_profile = self.user('Gone Away', 'gone@example.com', active=False,
                                             with_profile=False)
        # Slug collisions: all three reduce to "john-doe".
        self.user('John_Doe', 'j1@example.com')
        self.user('john-doe', 'j2@example.com')
        self.user('John Doe', 'j3@example.com')
        # Differ only by case; one has a profile, the other does not.
        self.bob_upper = self.user('Bob', 'bob1@example.com')
        self.bob_lower = self.user('bob', 'bob2@example.com', with_profile=False)
        Work = self.old_apps.get_model('portman', 'WorkExperience')
        Work.objects.create(profile=self.old_apps.get_model('portman', 'Profile').objects.get(
            user=self.active), company_name='Acme', position='Dev', start_date=D(2020, 1, 1),
            end_date=None)

    def test_upgrade_keeps_every_user_with_a_unique_valid_profile(self):
        self.build_legacy_rows()
        User, Profile = self.upgrade()
        self.assertEqual(Profile.objects.count(), User.objects.count())
        names = list(Profile.objects.values_list('username', flat=True))
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(3 <= len(n) <= 30 for n in names))
        self.assertEqual(Profile.objects.get(user__username='Alice').username, 'alice')
        self.assertEqual(Profile.objects.get(user__username='NoProfile').username, 'noprofile')
        john = sorted(n for n in names if n.startswith('john-doe'))
        self.assertEqual(len(john), 3)
        self.assertEqual({Profile.objects.get(user__username='Bob').username,
                          Profile.objects.get(user__username='bob').username} & {'bob'}, {'bob'})
        self.assertEqual(len({Profile.objects.get(user__username='Bob').username,
                              Profile.objects.get(user__username='bob').username}), 2)

    def test_active_users_stay_verified_and_inactive_ones_cannot_reactivate(self):
        self.build_legacy_rows()
        User, Profile = self.upgrade()
        alice = Profile.objects.get(user__username='Alice')
        self.assertTrue(alice.email_verified)
        self.assertFalse(alice.suspended)
        self.assertIsNotNone(alice.verified_at)
        backfilled = Profile.objects.get(user__username='NoProfile')
        self.assertTrue(backfilled.email_verified)
        for name in ('Dormant', 'Gone Away'):
            profile = Profile.objects.get(user__username=name)
            self.assertFalse(profile.email_verified, name)
            self.assertTrue(profile.suspended, name)

    def test_inactive_legacy_user_cannot_reactivate_through_resend(self):
        from django.core import mail
        from django.core.cache import cache
        from django.test import Client
        self.build_legacy_rows()
        self.upgrade()
        cache.clear()
        client = Client()
        client.post('/verify/resend/', {'email': 'dormant@example.com'})
        self.assertEqual(mail.outbox, [])
        from django.contrib.auth.models import User
        self.assertFalse(User.objects.get(username='Dormant').is_active)

    def test_open_ended_jobs_become_current(self):
        self.build_legacy_rows()
        self.upgrade()
        from portman.models import WorkExperience
        self.assertTrue(WorkExperience.objects.get(company_name='Acme').is_current)

    def test_email_uniqueness_is_enforced_after_upgrade(self):
        self.build_legacy_rows()
        User, _ = self.upgrade()
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create(username='another', email='ALICE@example.com')
        User.objects.create(username='blank-1', email='')
        User.objects.create(username='blank-2', email='')

    def test_duplicate_emails_abort_the_upgrade_without_printing_addresses(self):
        self.build_legacy_rows()
        self.user('Alice Two', 'ALICE@example.com')
        self.user('Alice Three', 'alice@EXAMPLE.com')
        self.user('Carol', 'carol@example.com')
        self.user('Carol Too', 'carol@example.com')
        with self.assertRaises(RuntimeError) as ctx:
            migrate_to(latest_targets())
        message = str(ctx.exception)
        self.assertIn('2 email address(es)', message)
        self.assertIn('5 accounts', message)
        self.assertNotIn('alice', message.lower().replace('alice ', ''))
        self.assertNotIn('@', message)
        self.assertNotIn('example.com', message)
        # Resolve the clash, as the message asks, and the upgrade completes.
        # Delete through the models as of where the upgrade stopped (0027): the live ones would
        # cascade into tables that newer migrations have not created yet.
        stopped = [('portman', '0027_suspend_legacy_inactive')]
        StoppedUser = MigrationExecutor(connection).loader.project_state(stopped).apps.get_model('auth', 'User')
        StoppedUser.objects.filter(username__in=['Alice Two', 'Alice Three', 'Carol Too']).delete()
        User, Profile = self.upgrade()
        self.assertTrue(Profile.objects.filter(user__username='Alice').exists())
