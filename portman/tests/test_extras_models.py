"""Data model for the v1 extras: new fields, constraints, caps, export, deletion and purge."""
import datetime
import io
import json

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from portman import models as m
from portman import validators as rules
from portman.services import accounts, export_data, views_counter

from .helpers import PASSWORD

DAY = datetime.date(2020, 1, 1)


def make_user(name):
    return User.objects.create_user(name, f'{name}@example.com', PASSWORD)


def make_project(profile, title='Proj', **extra):
    return m.Project.objects.create(
        profile=profile, title=title, description='d', tools_used='x', start_date=DAY, **extra)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user('jane-doe')
        self.p = self.user.profile
        self.project = make_project(self.p)
        self.other = make_user('other-guy').profile


class FieldTests(Base):
    def test_share_link_defaults(self):
        link = m.ShareLink.objects.create(profile=self.p)
        self.assertEqual(link.label, '')
        self.assertEqual(link.open_count, 0)
        self.assertIsNone(link.first_opened_at)
        self.assertIsNone(link.last_opened_at)
        self.assertEqual(list(link.projects.all()), [])
        link.projects.add(self.project)
        self.assertEqual(list(self.project.share_links.all()), [link])

    def test_share_link_label_cap(self):
        link = m.ShareLink(profile=self.p, label='x' * 81)
        with self.assertRaises(ValidationError) as ctx:
            link.full_clean()
        self.assertIn('label', ctx.exception.message_dict)

    def test_one_open_per_link_visitor_and_day(self):
        link = m.ShareLink.objects.create(profile=self.p)
        m.ShareLinkOpen.objects.create(link=link, visitor_hash='h' * 64, day=DAY)
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.ShareLinkOpen.objects.create(link=link, visitor_hash='h' * 64, day=DAY)
        m.ShareLinkOpen.objects.create(link=link, visitor_hash='h' * 64,
                                       day=DAY + datetime.timedelta(days=1))
        self.assertEqual(link.opens.count(), 2)
        link.delete()
        self.assertEqual(m.ShareLinkOpen.objects.count(), 0)

    def test_project_story_fields_are_optional_and_capped(self):
        self.project.full_clean()
        for name in ('problem', 'approach', 'outcome'):
            self.assertEqual(getattr(self.project, name), '')
            setattr(self.project, name, 'x' * 3001)
        with self.assertRaises(ValidationError) as ctx:
            self.project.full_clean()
        self.assertEqual(set(ctx.exception.message_dict), {'problem', 'approach', 'outcome'})

    def test_video_url_is_http_only(self):
        self.project.video_url = 'ftp://example.com/v'
        with self.assertRaises(ValidationError) as ctx:
            self.project.full_clean()
        self.assertIn('video_url', ctx.exception.message_dict)
        self.project.video_url = 'https://vimeo.com/1'
        self.project.full_clean()

    def test_github_repo_id_unique_per_profile_when_set(self):
        make_project(self.p, 'a', github_repo_id=7)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_project(self.p, 'b', github_repo_id=7)
        make_project(self.other, 'c', github_repo_id=7)
        make_project(self.p, 'd')       # unset ids never clash
        make_project(self.p, 'e')

    def test_skill_projects(self):
        skill = m.Skill.objects.create(profile=self.p, name='Python', level='Expert')
        skill.projects.add(self.project)
        self.assertEqual(list(self.project.skills.all()), [skill])

    def test_projects_of_another_profile_cannot_be_linked(self):
        skill = m.Skill.objects.create(profile=self.p, name='Python', level='Expert')
        link = m.ShareLink.objects.create(profile=self.p)
        foreign = make_project(self.other)
        for attempt in (lambda: skill.projects.add(foreign),
                        lambda: link.projects.set([foreign]),
                        lambda: foreign.skills.add(skill),
                        lambda: foreign.share_links.add(link)):
            with self.assertRaises(ValidationError), transaction.atomic():
                attempt()
        self.assertEqual(skill.projects.count() + link.projects.count(), 0)


class LanguageTests(Base):
    def test_language(self):
        lang = m.Language.objects.create(profile=self.p, name='Hindi', level='native')
        lang.full_clean()
        self.assertEqual(list(self.p.languages.all()), [lang])
        self.assertEqual(str(lang), 'Hindi (native)')
        self.assertEqual([c for c, _ in m.Language.LEVEL_CHOICES],
                         ['basic', 'conversational', 'fluent', 'native'])

    def test_validation_and_order(self):
        with self.assertRaises(ValidationError) as ctx:
            m.Language(profile=self.p, name='x' * 61, level='expert').full_clean()
        self.assertEqual(set(ctx.exception.message_dict), {'name', 'level'})
        b = m.Language.objects.create(profile=self.p, name='b', level='basic', position=2)
        a = m.Language.objects.create(profile=self.p, name='a', level='basic', position=1)
        self.assertEqual(list(self.p.languages.all()), [a, b])

    def test_cap(self):
        self.assertEqual(rules.MAX_ITEMS['language'], 20)

    def test_admin_pages(self):
        User.objects.create_superuser('root', 'root@example.com', PASSWORD)
        self.client.login(username='root', password=PASSWORD)
        m.Language.objects.create(profile=self.p, name='Hindi', level='native')
        skill = m.Skill.objects.create(profile=self.p, name='Python', level='Expert')
        self.assertContains(self.client.get(reverse('admin:portman_language_changelist')), 'Hindi')
        for url in (reverse('admin:portman_skill_change', args=[skill.pk]),
                    reverse('admin:portman_profile_change', args=[self.p.pk])):
            # Project links are the owner's to pick: no cross-profile multiselect in admin.
            self.assertNotContains(self.client.get(url), 'projects" multiple')


class ExportAndDeletionTests(Base):
    def setUp(self):
        super().setUp()
        self.link = m.ShareLink.objects.create(
            profile=self.p, label='Acme', open_count=1,
            first_opened_at=timezone.now(), last_opened_at=timezone.now())
        self.link.projects.add(self.project)
        m.ShareLinkOpen.objects.create(link=self.link, visitor_hash='a1b2' * 16, day=DAY)
        skill = m.Skill.objects.create(profile=self.p, name='Python', level='Expert')
        skill.projects.add(self.project)
        m.Language.objects.create(profile=self.p, name='Hindi', level='native')
        m.Language.objects.create(profile=self.other, name='Secret-Other', level='basic')
        m.Project.objects.filter(pk=self.project.pk).update(
            problem='the-problem', approach='the-approach', outcome='the-outcome',
            video_url='https://vimeo.com/1', github_repo_id=99)

    def test_export_covers_new_data_without_secrets(self):
        body = json.dumps(export_data.build(self.user), default=str)
        data = json.loads(body)
        project = data['project'][0]
        self.assertEqual(project['problem'], 'the-problem')
        self.assertEqual(project['approach'], 'the-approach')
        self.assertEqual(project['outcome'], 'the-outcome')
        self.assertEqual(project['video_url'], 'https://vimeo.com/1')
        self.assertEqual(project['github_repo_id'], 99)
        self.assertEqual(data['skill'][0]['projects'], ['Proj'])
        self.assertEqual(data['language'], [{'name': 'Hindi', 'level': 'native', 'position': 0}])
        link = data['share_links'][0]
        self.assertEqual(link['label'], 'Acme')
        self.assertEqual(link['open_count'], 1)
        self.assertEqual(link['projects'], ['Proj'])
        self.assertTrue(link['first_opened_at'] and link['last_opened_at'])
        self.assertNotIn(self.link.key, body)
        self.assertNotIn('a1b2a1b2', body)
        self.assertNotIn('visitor_hash', body)
        self.assertNotIn('Secret-Other', body)

    def test_delete_account_removes_new_data(self):
        accounts.delete_account(self.user)
        for model in (m.ShareLink, m.ShareLinkOpen, m.Skill, m.Project,
                      m.ShareLink.projects.through, m.Skill.projects.through):
            self.assertEqual(model.objects.count(), 0, model)
        self.assertEqual(m.Language.objects.get().profile, self.other)


class PurgeTests(Base):
    def setUp(self):
        super().setUp()
        self.link = m.ShareLink.objects.create(profile=self.p, open_count=2)
        now = timezone.now()
        self.old = m.ShareLinkOpen.objects.create(
            link=self.link, visitor_hash='old', day=DAY, opened_at=now - datetime.timedelta(hours=25))
        self.new = m.ShareLinkOpen.objects.create(
            link=self.link, visitor_hash='new', day=DAY, opened_at=now - datetime.timedelta(hours=23))

    def test_purge_removes_only_expired_opens_and_keeps_totals(self):
        self.assertEqual(views_counter.purge_old_hashes(), 1)
        self.assertEqual(list(m.ShareLinkOpen.objects.all()), [self.new])
        self.link.refresh_from_db()
        self.assertEqual(self.link.open_count, 2)

    def test_command_purges_opens(self):
        call_command('purge_view_hashes', stdout=io.StringIO())
        self.assertEqual(list(m.ShareLinkOpen.objects.all()), [self.new])
