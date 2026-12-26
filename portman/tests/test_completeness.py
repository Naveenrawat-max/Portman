import datetime

from django.contrib.auth.models import User
from django.test import TestCase

from portman.models import Project, Skill
from portman.services.completeness import compute

from .helpers import PASSWORD as PW


class CompletenessTests(TestCase):
    def setUp(self):
        self.profile = User.objects.create_user('meter-user', 'm@example.com', PW).profile

    def test_empty_profile_has_low_score_and_suggestions(self):
        result = compute(self.profile)
        self.assertLess(result.percent, 20)
        keys = [s.key for s in result.suggestions]
        for expected in ('photo', 'headline', 'bio', 'experience', 'projects', 'skills'):
            self.assertIn(expected, keys)

    def test_filling_sections_raises_score_and_drops_suggestion(self):
        before = compute(self.profile)
        Skill.objects.create(profile=self.profile, name='Python', level='Expert')
        Project.objects.create(profile=self.profile, title='P', description='d', tools_used='x',
                               start_date=datetime.date(2020, 1, 1))
        after = compute(self.profile)
        self.assertGreater(after.percent, before.percent)
        keys = [s.key for s in after.suggestions]
        self.assertNotIn('skills', keys)
        self.assertNotIn('projects', keys)
