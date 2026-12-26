import datetime
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from portman import models as m
from portman.tests.test_images import make_image

from .helpers import PASSWORD as PW

# key -> (model, valid POST data, field used to recognise the object, related name)
SECTIONS = {
    'work_experience': (m.WorkExperience, dict(
        company_name='Acme', position='Dev', start_date='2020-01-01', end_date='2021-01-01',
        employment_type='full_time', location='Berlin', description='x'), 'company_name', 'work_experiences'),
    'project': (m.Project, dict(
        title='Proj', role='Lead', description='d', tools_used='Django', start_date='2020-01-01',
        end_date='2020-06-01', live_url='https://e.com', repository_url='https://g.com/x'), 'title', 'projects'),
    'education': (m.Education, dict(
        school_name='MIT', degree='BSc', field_of_study='CS', start_date='2015', end_date='2019'),
        'school_name', 'education'),
    'skill': (m.Skill, dict(name='Python', level='Expert'), 'name', 'skills'),
    'technology': (m.ToolTechnology, dict(name='Django', category='Framework'), 'name', 'tools'),
    'certification': (m.Certification, dict(
        title='AWS', organization='Amazon', issue_date='2021-01-01', expiration_date='2024-01-01',
        credential_url='https://c.com'), 'title', 'certifications'),
    'publication': (m.Publication, dict(
        title='Paper', description='d', publication_date='2022-01-01', link='https://p.com'),
        'title', 'publications'),
    'achievement': (m.Achievement, dict(title='Award', description='d', date='2022-01-01'),
                    'title', 'achievements'),
    'link': (m.CustomLink, dict(label='Blog', url='https://blog.example.com'), 'label', 'links'),
}


def make_user(name):
    cache.clear()
    return User.objects.create_user(name, f'{name}@example.com', PW)


class BuilderBase(TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.enterContext(override_settings(MEDIA_ROOT=tmp))
        self.user = make_user('alice')
        self.other = make_user('bob')
        self.client.login(username='alice', password=PW)

    def make(self, key, profile=None, **over):
        model, data, _, _ = SECTIONS[key]
        profile = profile or self.user.profile
        data = {**data, **over}
        fk = 'user_profile' if key == 'education' else 'profile'
        clean = {}
        for k, val in data.items():
            if k.endswith('date') and key != 'education':
                val = datetime.date.fromisoformat(val)
            clean[k] = val
        return model.objects.create(**{fk: profile}, **clean)


class SectionCrudTests(BuilderBase):
    def test_add(self):
        for key, (model, data, field, rel) in SECTIONS.items():
            with self.subTest(key=key):
                resp = self.client.post(reverse(f'add_{key}'), data)
                self.assertRedirects(resp, reverse('dashboard'), fetch_redirect_response=False)
                self.assertEqual(getattr(self.user.profile, rel).count(), 1)

    def test_add_get_shows_form(self):
        for key in SECTIONS:
            with self.subTest(key=key):
                self.assertEqual(self.client.get(reverse(f'add_{key}')).status_code, 200)

    def test_invalid_add_rerenders_with_errors(self):
        resp = self.client.post(reverse('add_skill'), {'name': '', 'level': 'Expert'})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(self.user.profile.skills.exists())

    def test_edit(self):
        for key, (model, data, field, rel) in SECTIONS.items():
            with self.subTest(key=key):
                obj = self.make(key)
                new = {**data, field: 'Changed'}
                if key == 'link':
                    new['url'] = 'https://blog.example.com'
                self.assertEqual(self.client.get(reverse(f'edit_{key}', args=[obj.pk])).status_code, 200)
                resp = self.client.post(reverse(f'edit_{key}', args=[obj.pk]), new)
                self.assertRedirects(resp, reverse('dashboard'), fetch_redirect_response=False)
                obj.refresh_from_db()
                self.assertEqual(getattr(obj, field), 'Changed')

    def test_delete(self):
        for key in SECTIONS:
            with self.subTest(key=key):
                obj = self.make(key)
                resp = self.client.post(reverse(f'delete_{key}', args=[obj.pk]))
                self.assertRedirects(resp, reverse('dashboard'), fetch_redirect_response=False)
                self.assertFalse(type(obj).objects.filter(pk=obj.pk).exists())

    def test_delete_requires_post(self):
        obj = self.make('skill')
        self.assertEqual(self.client.get(reverse('delete_skill', args=[obj.pk])).status_code, 405)
        self.assertTrue(m.Skill.objects.filter(pk=obj.pk).exists())

    def test_new_items_are_appended_in_order(self):
        for name in ('A', 'B', 'C'):
            self.client.post(reverse('add_skill'), {'name': name, 'level': 'Expert'})
        self.assertEqual([s.name for s in self.user.profile.skills.all()], ['A', 'B', 'C'])


class AuthAndOwnershipTests(BuilderBase):
    def test_anonymous_redirected_to_login(self):
        self.client.logout()
        urls = [reverse('dashboard'), reverse('edit_profile'), reverse('set_visibility')]
        for key in SECTIONS:
            urls += [reverse(f'add_{key}'), reverse(f'edit_{key}', args=[1]),
                     reverse(f'delete_{key}', args=[1]), reverse(f'move_{key}', args=[1])]
        urls += [reverse('add_project_image'), reverse('delete_project_image', args=[1]),
                 reverse('move_project_image', args=[1])]
        for url in urls:
            with self.subTest(url=url):
                for method in (self.client.get, self.client.post):
                    resp = method(url)
                    self.assertEqual(resp.status_code, 302)
                    self.assertIn(reverse('login'), resp['Location'])

    def test_other_users_objects_are_404(self):
        for key, (model, data, field, rel) in SECTIONS.items():
            with self.subTest(key=key):
                obj = self.make(key, profile=self.other.profile)
                self.assertEqual(self.client.get(reverse(f'edit_{key}', args=[obj.pk])).status_code, 404)
                self.assertEqual(self.client.post(
                    reverse(f'edit_{key}', args=[obj.pk]), {**data, field: 'Hacked'}).status_code, 404)
                self.assertEqual(self.client.post(reverse(f'delete_{key}', args=[obj.pk])).status_code, 404)
                self.assertEqual(self.client.post(
                    reverse(f'move_{key}', args=[obj.pk]), {'direction': 'up'}).status_code, 404)
                obj.refresh_from_db()
                self.assertNotEqual(getattr(obj, field), 'Hacked')

    def test_other_users_project_images_are_404(self):
        proj = self.make('project', profile=self.other.profile)
        img = m.ProjectImage.objects.create(
            project=proj, image=SimpleUploadedFile('x.jpg', make_image(), 'image/jpeg'))
        self.assertEqual(self.client.post(reverse('delete_project_image', args=[img.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('move_project_image', args=[img.pk]),
                                          {'direction': 'up'}).status_code, 404)
        resp = self.client.post(reverse('add_project_image'), {
            'project': proj.pk, 'image': SimpleUploadedFile('y.jpg', make_image(), 'image/jpeg')})
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(proj.images.count(), 1)


class ReorderTests(BuilderBase):
    def names(self):
        return [s.name for s in self.user.profile.skills.all()]

    def setUp(self):
        super().setUp()
        for name in ('A', 'B', 'C'):
            self.client.post(reverse('add_skill'), {'name': name, 'level': 'Expert'})
        self.a, self.b, self.c = list(self.user.profile.skills.all())

    def test_move_down_and_up(self):
        self.client.post(reverse('move_skill', args=[self.a.pk]), {'direction': 'down'})
        self.assertEqual(self.names(), ['B', 'A', 'C'])
        self.client.post(reverse('move_skill', args=[self.c.pk]), {'direction': 'up'})
        self.assertEqual(self.names(), ['B', 'C', 'A'])

    def test_edges_are_noops(self):
        self.client.post(reverse('move_skill', args=[self.a.pk]), {'direction': 'up'})
        self.client.post(reverse('move_skill', args=[self.c.pk]), {'direction': 'down'})
        self.assertEqual(self.names(), ['A', 'B', 'C'])

    def test_bad_direction_rejected(self):
        resp = self.client.post(reverse('move_skill', args=[self.a.pk]), {'direction': 'sideways'})
        self.assertEqual(resp.status_code, 400)

    def test_reordering_only_affects_own_profile(self):
        theirs = self.make('skill', profile=self.other.profile)
        self.client.post(reverse('move_skill', args=[self.a.pk]), {'direction': 'down'})
        theirs.refresh_from_db()
        self.assertEqual(theirs.position, 0)

    def test_move_works_for_work_experience(self):
        first = self.make('work_experience', company_name='One')
        second = self.make('work_experience', company_name='Two')
        self.client.post(reverse('move_work_experience', args=[first.pk]), {'direction': 'down'})
        self.assertEqual([w.company_name for w in self.user.profile.work_experiences.all()], ['Two', 'One'])


class SectionRulesTests(BuilderBase):
    def test_end_before_start_rejected(self):
        for key in ('work_experience', 'project'):
            _, data, _, rel = SECTIONS[key]
            resp = self.client.post(reverse(f'add_{key}'), {**data, 'start_date': '2021-05-01',
                                                            'end_date': '2020-05-01'})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(getattr(self.user.profile, rel).count(), 0)

    def test_education_year_order(self):
        _, data, _, _ = SECTIONS['education']
        resp = self.client.post(reverse('add_education'), {**data, 'start_date': '2019', 'end_date': '2015'})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(self.user.profile.education.exists())

    def test_current_job_clears_end_date(self):
        _, data, _, _ = SECTIONS['work_experience']
        self.client.post(reverse('add_work_experience'), {**data, 'is_current': 'on'})
        job = self.user.profile.work_experiences.get()
        self.assertTrue(job.is_current)
        self.assertIsNone(job.end_date)

    def test_max_three_featured_projects(self):
        _, data, _, _ = SECTIONS['project']
        for i in range(3):
            resp = self.client.post(reverse('add_project'), {**data, 'title': f'P{i}', 'featured': 'on'})
            self.assertEqual(resp.status_code, 302)
        resp = self.client.post(reverse('add_project'), {**data, 'title': 'P4', 'featured': 'on'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.user.profile.projects.count(), 3)
        resp = self.client.post(reverse('add_project'), {**data, 'title': 'P4'})
        self.assertEqual(resp.status_code, 302)

    def test_editing_a_featured_project_keeps_it_featured(self):
        _, data, _, _ = SECTIONS['project']
        for i in range(3):
            self.client.post(reverse('add_project'), {**data, 'title': f'P{i}', 'featured': 'on'})
        first = self.user.profile.projects.first()
        resp = self.client.post(reverse('edit_project', args=[first.pk]),
                                {**data, 'title': 'Renamed', 'featured': 'on'})
        self.assertEqual(resp.status_code, 302)

    def test_max_five_links(self):
        for i in range(5):
            self.client.post(reverse('add_link'), {'label': f'L{i}', 'url': 'https://e.com'})
        resp = self.client.post(reverse('add_link'), {'label': 'six', 'url': 'https://e.com'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.user.profile.links.count(), 5)

    def test_link_rejects_javascript_urls(self):
        resp = self.client.post(reverse('add_link'), {'label': 'x', 'url': 'javascript:alert(1)'})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(self.user.profile.links.exists())


class ProjectImageTests(BuilderBase):
    def setUp(self):
        super().setUp()
        self.project = self.make('project')

    def upload(self, data=None, name='p.jpg'):
        return self.client.post(reverse('add_project_image'), {
            'project': self.project.pk, 'caption': 'cap',
            'image': SimpleUploadedFile(name, data or make_image(), 'image/jpeg')})

    def test_upload_reencodes_and_stores(self):
        resp = self.upload(make_image(exif=True))
        self.assertRedirects(resp, reverse('dashboard'), fetch_redirect_response=False)
        img = self.project.images.get()
        from PIL import Image
        stored = Image.open(img.image.path)
        self.assertFalse(stored.getexif().get_ifd(0x8825))

    def test_max_six_images(self):
        for _ in range(6):
            self.upload()
        self.assertEqual(self.project.images.count(), 6)
        self.upload()
        self.assertEqual(self.project.images.count(), 6)

    def test_invalid_file_rejected(self):
        self.upload(b'not an image')
        self.assertEqual(self.project.images.count(), 0)

    def test_delete_removes_file(self):
        self.upload()
        img = self.project.images.get()
        path = img.image.path
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('delete_project_image', args=[img.pk]))
        self.assertFalse(m.ProjectImage.objects.exists())
        import os
        self.assertFalse(os.path.exists(path))

    def test_reorder_images(self):
        self.upload(); self.upload()
        first, second = list(self.project.images.all())
        self.client.post(reverse('move_project_image', args=[first.pk]), {'direction': 'down'})
        self.assertEqual(list(self.project.images.all()), [second, first])


class ProfileEditTests(BuilderBase):
    def setUp(self):
        super().setUp()

    def data(self, **over):
        base = dict(full_name='Alice Liddell', headline='Backend dev', bio='Hello', years_experience='5',
                    location='Paris', remote_preference='remote', salary_currency='EUR',
                    github='https://github.com/alice')
        return {**base, **over}

    def test_edit_saves_fields_and_name(self):
        resp = self.client.post(reverse('edit_profile'), self.data(open_to_work='on'))
        self.assertRedirects(resp, reverse('dashboard'), fetch_redirect_response=False)
        p = self.user.profile
        p.refresh_from_db()
        self.assertEqual((p.headline, p.years_experience, p.open_to_work), ('Backend dev', 5, True))
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.last_name), ('Alice', 'Liddell'))

    def test_limits(self):
        for over in ({'headline': 'x' * 121}, {'bio': 'x' * 1001},
                     {'years_experience': '61'}, {'years_experience': '-1'}, {'expected_salary': '-3'}):
            with self.subTest(over=over):
                self.assertEqual(self.client.post(reverse('edit_profile'), self.data(**over)).status_code, 200)

    def test_salary_is_optional(self):
        resp = self.client.post(reverse('edit_profile'), self.data(expected_salary=''))
        self.assertEqual(resp.status_code, 302)

    def test_photo_is_reencoded_and_old_one_removed(self):
        import os
        def photo(): return SimpleUploadedFile('me.jpg', make_image(exif=True), 'image/jpeg')
        self.client.post(reverse('edit_profile'), {**self.data(), 'profile_picture': photo()})
        p = self.user.profile
        p.refresh_from_db()
        first = p.profile_picture.path
        from PIL import Image
        self.assertFalse(Image.open(first).getexif().get_ifd(0x8825))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('edit_profile'), {**self.data(), 'profile_picture': photo()})
        p.refresh_from_db()
        self.assertNotEqual(p.profile_picture.path, first)
        self.assertFalse(os.path.exists(first))

    def test_old_photo_survives_until_commit(self):
        import os
        def photo(): return SimpleUploadedFile('me.jpg', make_image(), 'image/jpeg')
        self.client.post(reverse('edit_profile'), {**self.data(), 'profile_picture': photo()})
        p = self.user.profile
        p.refresh_from_db()
        first = p.profile_picture.path
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            self.client.post(reverse('edit_profile'), {**self.data(), 'profile_picture': photo()})
        self.assertTrue(os.path.exists(first))   # not deleted until the transaction commits
        self.assertTrue(callbacks)

    def test_gif_photo_rejected(self):
        gif = SimpleUploadedFile('a.gif', make_image('GIF', mode='P'), 'image/gif')
        resp = self.client.post(reverse('edit_profile'), {**self.data(), 'profile_picture': gif})
        self.assertEqual(resp.status_code, 200)
        self.user.profile.refresh_from_db()
        self.assertFalse(self.user.profile.profile_picture)

    def test_email_cannot_be_changed_here(self):
        self.client.post(reverse('edit_profile'), self.data(email='evil@example.com'))
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'alice@example.com')


class VisibilityTests(BuilderBase):
    def test_new_profile_is_hidden(self):
        self.assertEqual(self.user.profile.visibility, 'hidden')

    def test_publish_and_unpublish(self):
        self.client.post(reverse('set_visibility'), {'visibility': 'open'})
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.visibility, 'open')
        self.client.post(reverse('set_visibility'), {'visibility': 'hidden'})
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.visibility, 'hidden')

    def test_invalid_value_and_get_rejected(self):
        self.assertEqual(self.client.post(reverse('set_visibility'), {'visibility': 'x'}).status_code, 400)
        self.assertEqual(self.client.get(reverse('set_visibility')).status_code, 405)

    def test_only_affects_own_profile(self):
        self.client.post(reverse('set_visibility'), {'visibility': 'open'})
        self.other.profile.refresh_from_db()
        self.assertEqual(self.other.profile.visibility, 'hidden')


class DashboardPageTests(BuilderBase):
    def test_renders_meter_switch_and_items(self):
        for key in SECTIONS:
            self.make(key)
        resp = self.client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Profile completeness')
        self.assertContains(resp, 'Hidden')
        self.assertContains(resp, 'Acme')
        self.assertContains(resp, 'Blog')

    def test_shows_suggestions_when_empty(self):
        resp = self.client.get(reverse('dashboard'))
        self.assertContains(resp, 'Add a profile photo')

    def test_dashboard_shows_own_email_nowhere_but_page_renders(self):
        resp = self.client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'bob@example.com')
