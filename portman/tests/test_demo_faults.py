"""Faults seen in the local demo: GitHub list wording, broken links in the PDF, YouTube previews,
share-link times in UTC, and previews versus SQLite locking."""
import datetime
import json
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from portman.models import LinkPreview
from portman.services import github_import, link_fetch, link_previews, sharing

from .helpers import PASSWORD
from .test_link_fetch import FakeResp, Net, html_resp


def render(source, **context):
    return Template('{% load pdf_extras %}' + source).render(Context(context))


class GitHubDescription(SimpleTestCase):
    def test_listing_has_no_placeholder_that_reads_as_imported(self):
        repo = github_import._parse({'id': 1, 'name': 'tool', 'fork': False, 'owner': {'login': 'octo'},
                                     'html_url': 'https://github.com/octo/tool'}, 'octo')
        self.assertEqual(repo.description, '')


class PdfLinkDisplay(SimpleTestCase):
    def test_shorturl_drops_scheme_www_and_trailing_slash(self):
        self.assertEqual(render('{{ u|shorturl }}', u='https://www.example.com/a/'), 'example.com/a')

    def test_softwrap_breaks_after_separators_not_inside_words(self):
        out = render('{{ v|softwrap:23 }}', v='linkedin.com/in/alexandra-vandenberghe-okonkwo')
        self.assertEqual(out.split('<br/>'), ['linkedin.com/in/', 'alexandra-vandenberghe-', 'okonkwo'])

    def test_softwrap_email_breaks_at_at_sign(self):
        out = render('{{ v|softwrap:23 }}', v='alexandra.vandenberghe@example-mail.com')
        self.assertEqual(out.split('<br/>')[0], 'alexandra.vandenberghe@')


class VideoPreviews(SimpleTestCase):
    def test_youtube_uses_oembed(self):
        data = json.dumps({'title': 'My demo', 'author_name': 'Jo', 'provider_name': 'YouTube',
                           'thumbnail_url': 'https://i.ytimg.com/vi/x/hq.jpg'}).encode()
        oembed = 'https://www.youtube.com/oembed?format=json&url=https%3A%2F%2Fyoutu.be%2Fdemo1234567'
        with Net({oembed: FakeResp(200, {'content-type': 'application/json'}, data),
                  'https://i.ytimg.com/vi/x/hq.jpg': FakeResp(200, {'content-type': 'image/jpeg'}, b'img')}):
            result = link_fetch.fetch_preview('https://youtu.be/demo1234567')
        self.assertEqual((result.status, result.title, result.site_name), ('ok', 'My demo', 'YouTube'))
        self.assertEqual(result.image_data, b'img')

    def test_oembed_failure_falls_back_to_the_page(self):
        oembed = 'https://www.youtube.com/oembed?format=json&url=https%3A%2F%2Fyoutu.be%2Fdemo1234567'
        with Net({oembed: FakeResp(404, {}, b''), 'https://youtu.be/demo1234567': html_resp()}):
            result = link_fetch.fetch_preview('https://youtu.be/demo1234567')
        self.assertEqual(result.status, 'ok')


class ShareTimes(TestCase):
    def test_times_are_marked_for_local_display(self):
        user = User.objects.create_user('timed', 'timed@example.com', PASSWORD)
        sharing.create_link(user.profile, timezone.now() + datetime.timedelta(days=1))
        self.client.force_login(user)
        response = self.client.get(reverse('share'))
        self.assertContains(response, 'data-localtime')
        self.assertContains(response, 'UTC</time>')


class FetchHoldsNoTransaction(TransactionTestCase):
    def test_no_transaction_is_open_while_fetching(self):
        link_previews.ensure_rows(['https://example.com/x'])
        seen = []

        def fake(url):
            seen.append(connection.in_atomic_block)
            return link_fetch.PreviewResult('failed', error='x')

        with mock.patch.object(link_fetch, 'fetch_preview', fake):
            link_previews.refresh_row(LinkPreview.objects.get(), release_connection=True)
        self.assertEqual(seen, [False])


class SqliteSettings(SimpleTestCase):
    def test_sqlite_waits_for_locks_instead_of_failing(self):
        database = settings.DATABASES['default']
        if 'sqlite' not in database['ENGINE']:
            self.skipTest('SQLite only')
        self.assertEqual(database['OPTIONS']['transaction_mode'], 'IMMEDIATE')
        self.assertGreaterEqual(database['OPTIONS']['timeout'], 20)


class GitHubImportPlaceholder(TestCase):
    def test_import_still_gives_a_project_a_description(self):
        user = User.objects.create_user('imp', 'imp@example.com', PASSWORD)
        repo = github_import.Repo(id=7, name='tool', description='', tools='Git',
                                  url='https://github.com/octo/tool', homepage='', created=datetime.date(2024, 1, 1))
        github_import.import_repos(user.profile, [repo])
        self.assertEqual(user.profile.projects.get().description, 'tool (imported from GitHub)')
