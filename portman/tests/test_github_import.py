"""GitHub import: transport guarantees, listing, and creating projects. No real network."""
import datetime
import io
import json
from unittest import mock

import requests
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from portman import models as m
from portman import validators as rules
from portman.services import github_import as gh
from portman.tests.helpers import PASSWORD as PW


def repo(n=1, **kw):
    data = {'id': n, 'name': f'repo{n}', 'description': f'About {n}', 'fork': False, 'private': False,
            'language': 'Python', 'topics': ['django', 'api'], 'homepage': 'https://demo.example/x',
            'html_url': f'https://github.com/octo/repo{n}', 'created_at': '2023-04-05T10:00:00Z'}
    data.update(kw)
    return data


class FakeRaw:
    def __init__(self, body):
        self.buf = io.BytesIO(body)

    def read(self, n, decode_content=False):
        return self.buf.read(n)


class FakeResponse:
    def __init__(self, body=b'[]', status=200, headers=None):
        self.status_code = status
        self.headers = requests.structures.CaseInsensitiveDict(headers or {})
        self.raw = FakeRaw(body)

    def close(self):
        pass


def fake_get(response=None, data=None, **kw):
    if response is None:
        response = FakeResponse(json.dumps(data or []).encode(), **kw)
    return mock.patch.object(requests.Session, 'get', autospec=True, return_value=response)


class ParseUsername(SimpleTestCase):
    def test_accepts_names_and_profile_urls(self):
        for value in ('octo', ' @octo ', 'https://github.com/octo', 'https://www.github.com/octo/',
                      'github.com/octo/repo'):
            self.assertEqual(gh.parse_username(value), 'octo', value)

    def test_rejects_junk(self):
        for value in ('', None, '-x', 'a/b', '../etc', 'a b', 'x' * 40, 'https://evil.example/octo',
                      'oc?to', 'octo\n/x'):
            self.assertEqual(gh.parse_username(value), '', repr(value))


@override_settings(GITHUB_TOKEN='')
class Fetch(SimpleTestCase):
    def test_request_is_fixed_and_locked_down(self):
        with fake_get(data=[repo()]) as get:
            gh.fetch_repos('octo')
        session, url = get.call_args.args
        self.assertTrue(url.startswith('https://api.github.com/users/octo/repos?'))
        self.assertFalse(session.trust_env)
        kwargs = get.call_args.kwargs
        self.assertFalse(kwargs['allow_redirects'])
        self.assertTrue(kwargs['stream'])
        self.assertIsNotNone(kwargs['timeout'])
        self.assertNotIn('Authorization', kwargs['headers'])

    @override_settings(GITHUB_TOKEN='tok-123')
    def test_optional_token(self):
        with fake_get() as get:
            gh.fetch_repos('octo')
        self.assertEqual(get.call_args.kwargs['headers']['Authorization'], 'Bearer tok-123')

    def test_bad_username_never_reaches_the_network(self):
        with fake_get() as get, self.assertRaises(gh.GitHubError):
            gh.fetch_repos('../users')
        get.assert_not_called()

    def test_parses_and_filters(self):
        data = [repo(1), repo(2, fork=True), repo(3, private=True),
                repo(4, description=None, language=None, topics=[], homepage='not a url'),
                repo(5, homepage='demo.example', html_url='https://evil.example/x', created_at='junk'),
                {'id': 'bad', 'name': 'x'}, 'nonsense']
        with fake_get(data=data):
            repos = gh.fetch_repos('octo')
        self.assertEqual([r.id for r in repos], [1, 4, 5])
        first, bare, odd = repos
        self.assertEqual(first.tools, 'Python, django, api')
        self.assertEqual(first.homepage, 'https://demo.example/x')
        self.assertEqual(first.created, datetime.date(2023, 4, 5))
        self.assertEqual(bare.homepage, '')
        self.assertEqual(bare.description, '')   # the placeholder is added on import, not in the list
        self.assertTrue(bare.tools)
        self.assertEqual(odd.homepage, 'https://demo.example')
        self.assertEqual(odd.url, 'https://github.com/octo/repo5')
        self.assertIsNotNone(odd.created)

    def test_long_values_are_capped(self):
        with fake_get(data=[repo(1, name='n' * 500, description='d' * 9000, topics=['t' * 100] * 100,
                                 homepage='https://demo.example/' + 'a' * 300)]):
            (r,) = gh.fetch_repos('octo')
        self.assertLessEqual(len(r.name), 255)
        self.assertLessEqual(len(r.description), rules.TEXT_MAX)
        self.assertLessEqual(len(r.tools), rules.TEXT_MAX)
        self.assertEqual(r.homepage, '')

    def assert_error(self, expected, **kw):
        with fake_get(**kw), self.assertRaises(gh.GitHubError) as ctx:
            gh.fetch_repos('octo')
        self.assertIn(expected, str(ctx.exception))

    def test_unknown_user(self):
        self.assert_error('No GitHub user', status=404)

    def test_github_rate_limit(self):
        self.assert_error('limit', status=403, headers={'X-RateLimit-Remaining': '0'})
        self.assert_error('limit', status=429)

    def test_redirect_is_not_followed(self):
        self.assert_error('could not', status=301, headers={'Location': 'https://evil.example/'})

    def test_server_error_bad_json_and_wrong_shape(self):
        self.assert_error('could not', status=500)
        self.assert_error('could not', response=FakeResponse(b'<html>'))
        self.assert_error('could not', response=FakeResponse(b'{"a": 1}'))
        self.assert_error('could not', response=FakeResponse(b'[]', headers={'Content-Encoding': 'gzip'}))

    def test_size_cap(self):
        self.assert_error('could not', response=FakeResponse(b' ' * (gh.MAX_BYTES + 1)))

    def test_deadline(self):
        with mock.patch.object(gh.time, 'monotonic', side_effect=[0, 100, 100, 100]):
            self.assert_error('could not', data=[])

    def test_network_error(self):
        with mock.patch.object(requests.Session, 'get', side_effect=requests.ConnectTimeout()), \
                self.assertRaises(gh.GitHubError):
            gh.fetch_repos('octo')


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('jane-doe', 'jane@example.com', PW)
        self.profile = self.user.profile
        self.client.force_login(self.user)
        self.url = reverse('github_import')

    def post(self, ids, username='octo', data=None, **kw):
        with fake_get(data=data if data is not None else [repo(1), repo(2), repo(3)]):
            return self.client.post(self.url, {'username': username, 'repo': ids}, follow=True, **kw)

    def make_project(self, **kw):
        data = dict(profile=self.profile, title='P', description='d', tools_used='x',
                    start_date=datetime.date(2024, 1, 1))
        data.update(kw)
        return m.Project.objects.create(**data)


class Page(Base):
    def test_login_required(self):
        client = Client()
        for response in (client.get(self.url), client.post(self.url)):
            self.assertEqual(response.status_code, 302)
            self.assertIn('/login/', response['Location'])

    def test_form_prefilled_without_fetching(self):
        m.Profile.objects.filter(pk=self.profile.pk).update(github='https://github.com/octo')
        with fake_get() as get:
            response = self.client.get(self.url)
        get.assert_not_called()
        self.assertEqual(response.context['form']['username'].value(), 'octo')
        self.assertIsNone(response.context['repos'])

    def test_lists_repos_and_marks_imported(self):
        self.make_project(github_repo_id=2)
        with fake_get(data=[repo(1), repo(2)]):
            response = self.client.get(self.url, {'username': 'octo'})
        self.assertEqual([(r.id, r.imported) for r in response.context['repos']], [(1, False), (2, True)])
        self.assertContains(response, 'repo1')
        self.assertEqual(response.context['remaining'], rules.MAX_ITEMS['project'] - 1)
        self.assertIn('no-store', response['Cache-Control'])

    def test_invalid_username_shows_form_error(self):
        with fake_get() as get:
            response = self.client.get(self.url, {'username': 'a b'})
        get.assert_not_called()
        self.assertTrue(response.context['form'].errors)

    def test_github_error_is_shown(self):
        with fake_get(status=404):
            response = self.client.get(self.url, {'username': 'ghost'})
        self.assertContains(response, 'No GitHub user')
        self.assertIsNone(response.context['repos'])

    def test_fetch_rate_limit_ten_per_hour_and_cache(self):
        with fake_get(data=[repo(1)]) as get:
            for i in range(10):
                self.client.get(self.url, {'username': f'user{i}'})
            self.client.get(self.url, {'username': 'user9'})   # cached: free
            response = self.client.get(self.url, {'username': 'user10'})
        self.assertEqual(get.call_count, 10)
        self.assertContains(response, 'Try again in an hour')


class Import(Base):
    def test_creates_selected_projects(self):
        self.make_project(position=4)
        response = self.post(['1', '3'])
        self.assertRedirects(response, reverse('dashboard'))
        first, third = m.Project.objects.filter(github_repo_id__isnull=False).order_by('position')
        self.assertEqual((first.github_repo_id, third.github_repo_id), (1, 3))
        self.assertEqual((first.position, third.position), (5, 6))
        self.assertEqual(first.title, 'repo1')
        self.assertEqual(first.description, 'About 1')
        self.assertEqual(first.tools_used, 'Python, django, api')
        self.assertEqual(first.repository_url, 'https://github.com/octo/repo1')
        self.assertEqual(first.live_url, 'https://demo.example/x')
        self.assertEqual(first.start_date, datetime.date(2023, 4, 5))
        first.full_clean()

    def test_reuses_the_listing(self):
        with fake_get(data=[repo(1)]) as get:
            self.client.get(self.url, {'username': 'octo'})
            self.client.post(self.url, {'username': 'octo', 'repo': ['1']})
        self.assertEqual(get.call_count, 1)
        self.assertEqual(m.Project.objects.count(), 1)

    def test_skips_already_imported(self):
        self.post(['1'])
        response = self.post(['1', '2'])
        self.assertEqual(m.Project.objects.count(), 2)
        self.assertContains(response, 'already imported')

    def test_project_cap(self):
        for _ in range(rules.MAX_ITEMS['project'] - 1):
            self.make_project()
        response = self.post(['1', '2'])
        self.assertEqual(m.Project.objects.count(), rules.MAX_ITEMS['project'])
        self.assertContains(response, 'at most')

    def test_only_listed_ids_count(self):
        response = self.post(['999', 'abc'])
        self.assertEqual(m.Project.objects.count(), 0)
        self.assertContains(response, 'Choose at least one')

    def test_bad_username_and_github_error(self):
        response = self.post(['1'], username='a b')
        self.assertEqual(m.Project.objects.count(), 0)
        with fake_get(status=500):
            response = self.client.post(self.url, {'username': 'octo', 'repo': ['1']}, follow=True)
        self.assertContains(response, 'could not')
        self.assertEqual(m.Project.objects.count(), 0)

    def test_csrf_and_method(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.url, {'username': 'octo', 'repo': '1'}).status_code, 403)
        self.assertEqual(self.client.delete(self.url).status_code, 405)

    def test_other_users_imports_are_independent(self):
        other = User.objects.create_user('bob-roe', 'bob@example.com', PW).profile
        m.Project.objects.create(profile=other, title='P', description='d', tools_used='x',
                                 start_date=datetime.date(2024, 1, 1), github_repo_id=1)
        self.post(['1'])
        self.assertEqual(m.Project.objects.filter(profile=self.profile).count(), 1)
