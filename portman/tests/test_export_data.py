import datetime
import json

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from portman import models as m

from .helpers import PASSWORD as PW
URL = '/dashboard/export-data/'


class ExportTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'jane@example.com', PW, first_name='Jane')
        self.p = self.user.profile
        self.p.headline = 'Engineer'
        self.p.phone_number = '+15550001111'
        self.p.save()
        self.project = m.Project.objects.create(
            profile=self.p, title='Proj', description='d', start_date=datetime.date(2020, 1, 1))
        m.Skill.objects.create(profile=self.p, name='Python', level='Expert')
        self.link = m.ShareLink.objects.create(profile=self.p)
        m.DailyViewCount.objects.create(profile=self.p, day=timezone.localdate(), count=4)
        m.Report.objects.create(profile=self.p, reason='spam', details='about jane')
        self.other = User.objects.create_user('other-guy', 'o@example.com', PW)
        m.Skill.objects.create(profile=self.other.profile, name='Secret-Other', level='Beginner')

    def get(self):
        self.client.login(username='jane-doe', password=PW)
        return self.client.get(URL)

    def test_requires_login(self):
        r = self.client.get(URL)
        self.assertEqual(r.status_code, 302)

    def test_json_download(self):
        r = self.get()
        self.assertEqual(r.status_code, 200)
        self.assertIn('application/json', r['Content-Type'])
        self.assertIn('attachment', r['Content-Disposition'])
        self.assertIn('jane-doe', r['Content-Disposition'])
        self.assertIn('no-store', r['Cache-Control'])
        data = json.loads(r.content)
        self.assertEqual(data['account']['email'], 'jane@example.com')
        self.assertEqual(data['account']['username'], 'jane-doe')
        self.assertEqual(data['profile']['headline'], 'Engineer')
        self.assertEqual(data['profile']['phone_number'], '+15550001111')
        self.assertEqual(data['project'][0]['title'], 'Proj')
        self.assertEqual(data['skill'][0]['name'], 'Python')
        self.assertEqual(data['daily_view_counts'][0]['count'], 4)

    def test_excludes_secrets_and_other_users(self):
        body = self.get().content.decode()
        self.assertNotIn(self.link.key, body)
        self.assertNotIn('password', body.lower().replace('"password_changed', ''))
        self.assertNotIn(self.user.password, body)
        self.assertNotIn('Secret-Other', body)
        self.assertNotIn('about jane', body)
        self.assertNotIn('visitor_hash', body)

    def test_share_links_metadata_without_key(self):
        data = json.loads(self.get().content)
        self.assertEqual(len(data['share_links']), 1)
        self.assertNotIn('key', data['share_links'][0])

    def test_includes_every_section(self):
        from portman.sections import SECTIONS
        data = json.loads(self.get().content)
        for s in SECTIONS:
            self.assertIn(s.key, data)

    def test_project_images_listed_by_file_name(self):
        m.ProjectImage.objects.create(project=self.project, image='projects/a.png', caption='c')
        data = json.loads(self.get().content)
        self.assertEqual(data['project'][0]['images'][0]['image'], 'projects/a.png')

    def test_rate_limited(self):
        self.client.login(username='jane-doe', password=PW)
        codes = [self.client.get(URL).status_code for _ in range(7)]
        self.assertEqual(codes[-1], 429)
        self.assertEqual(codes[0], 200)

    def test_post_not_allowed(self):
        self.client.login(username='jane-doe', password=PW)
        self.assertEqual(self.client.post(URL).status_code, 405)
