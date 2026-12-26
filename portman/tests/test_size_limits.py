import datetime

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from portman import models as m
from portman import validators as rules

from .helpers import PASSWORD as PW

D = datetime.date


class TextCapTests(TestCase):
    def test_validator_boundaries(self):
        rules.validate_long_text('x' * rules.TEXT_MAX)
        with self.assertRaises(ValidationError):
            rules.validate_long_text('x' * (rules.TEXT_MAX + 1))
        rules.validate_long_text('')
        rules.validate_long_text(None)

    def test_model_fields_have_the_cap(self):
        fields = [(m.Project, 'description'), (m.Project, 'tools_used'),
                  (m.WorkExperience, 'description'), (m.Education, 'description'),
                  (m.Publication, 'description'), (m.Achievement, 'description')]
        for model, name in fields:
            validators = model._meta.get_field(name).validators
            self.assertIn(rules.validate_long_text, validators, f'{model.__name__}.{name}')


class FormCapTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('jane-doe', 'j@example.com', PW)
        self.profile = self.user.profile
        self.client.force_login(self.user)

    def add_project(self, **kw):
        data = {'title': 'T', 'description': 'd', 'tools_used': 'Django', 'start_date': '2020-01-01'}
        data.update(kw)
        return self.client.post(reverse('add_project'), data)

    def test_long_description_rejected(self):
        r = self.add_project(description='x' * (rules.TEXT_MAX + 1))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(m.Project.objects.count(), 0)

    def test_long_tools_used_rejected(self):
        r = self.add_project(tools_used='x' * (rules.TEXT_MAX + 1))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(m.Project.objects.count(), 0)

    def test_description_at_cap_accepted(self):
        self.assertEqual(self.add_project(description='x' * rules.TEXT_MAX).status_code, 302)

    def test_item_cap_per_section(self):
        for i in range(rules.MAX_ITEMS['project']):
            m.Project.objects.create(profile=self.profile, title=f'p{i}', description='d',
                                     tools_used='t', start_date=D(2020, 1, 1))
        r = self.add_project()
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'at most')
        self.assertEqual(m.Project.objects.count(), rules.MAX_ITEMS['project'])

    def test_skill_cap_and_other_users_not_counted(self):
        other = User.objects.create_user('other-guy', 'o@example.com', PW).profile
        for i in range(rules.MAX_ITEMS['skill']):
            m.Skill.objects.create(profile=other, name=f's{i}', level='Expert')
        self.assertEqual(self.client.post(
            reverse('add_skill'), {'name': 'Py', 'level': 'Expert'}).status_code, 302)
        for i in range(rules.MAX_ITEMS['skill'] - 1):
            m.Skill.objects.create(profile=self.profile, name=f'k{i}', level='Expert')
        self.assertEqual(self.client.post(
            reverse('add_skill'), {'name': 'Over', 'level': 'Expert'}).status_code, 200)

    def test_editing_at_cap_is_allowed(self):
        for i in range(rules.MAX_ITEMS['skill']):
            m.Skill.objects.create(profile=self.profile, name=f's{i}', level='Expert')
        skill = self.profile.skills.first()
        r = self.client.post(reverse('edit_skill', args=[skill.pk]), {'name': 'Renamed', 'level': 'Expert'})
        self.assertEqual(r.status_code, 302)
