"""Read a user's public repositories from GitHub for the "Import from GitHub" page.

The only outside host is api.github.com, over HTTPS, and the only thing sent is the username the
user typed (plus the optional server token). No proxies or netrc from the environment, no
redirects, a time limit and a response size cap.
"""
import datetime
import json
import logging
import re
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .. import validators as rules
from ..models import Profile, Project
from . import ordering
from .link_fetch import clean_text

logger = logging.getLogger(__name__)

API = 'https://api.github.com'
USER_AGENT = 'PortmanGitHubImport/1.0'
TIMEOUT = (3.0, 5.0)        # connect, read
TOTAL_DEADLINE = 10.0
MAX_BYTES = 2 * 1024 * 1024
PER_PAGE = 100              # one page: the most recently pushed repositories
CHUNK = 8192
MAX_NAME, MAX_URL = 255, 200
_USERNAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}')
_FAILED = 'GitHub could not be reached just now. Try again in a few minutes.'


class GitHubError(Exception):
    """The message is safe to show to the user."""


@dataclass
class Repo:
    id: int
    name: str
    description: str
    tools: str
    url: str
    homepage: str
    created: datetime.date
    imported: bool = False


def parse_username(value):
    """The GitHub username from a name or a github.com address, or '' when it is neither."""
    text = (value or '').strip()
    if '/' in text:
        parts = urlsplit(text if '://' in text else f'https://{text}')
        if parts.hostname not in ('github.com', 'www.github.com'):
            return ''
        text = parts.path.strip('/').split('/')[0]
    text = text.removeprefix('@')
    return text if _USERNAME.fullmatch(text) else ''


def _get(url):
    """One GET without redirects. Returns (status, headers, body)."""
    deadline = time.monotonic() + TOTAL_DEADLINE
    headers = {'User-Agent': USER_AGENT, 'Accept': 'application/vnd.github+json',
               'Accept-Encoding': 'identity'}
    token = getattr(settings, 'GITHUB_TOKEN', '')
    if token:
        headers['Authorization'] = f'Bearer {token}'
    with requests.Session() as session:
        session.trust_env = False
        response = session.get(url, headers=headers, stream=True, allow_redirects=False, timeout=TIMEOUT)
        try:
            body = bytearray()
            if response.status_code == 200:
                if response.headers.get('content-encoding', 'identity').lower() != 'identity':
                    raise GitHubError(_FAILED)
                while chunk := response.raw.read(CHUNK, decode_content=False):
                    body += chunk
                    if len(body) > MAX_BYTES or time.monotonic() > deadline:
                        raise GitHubError(_FAILED)
            return response.status_code, response.headers, bytes(body)
        finally:
            response.close()


def fetch_repos(username):
    """Public, non-fork repositories, most recently pushed first. Raises GitHubError."""
    if not _USERNAME.fullmatch(username or ''):
        raise GitHubError('Enter a valid GitHub username.')
    try:
        status, headers, body = _get(
            f'{API}/users/{username}/repos?type=owner&sort=pushed&per_page={PER_PAGE}')
        if status == 404:
            raise GitHubError(f'No GitHub user called "{username}" was found.')
        if status == 429 or (status == 403 and headers.get('x-ratelimit-remaining') == '0'):
            raise GitHubError("GitHub's request limit has been reached. Try again in an hour.")
        if status != 200:
            logger.warning('GitHub answered status %s', status)
            raise GitHubError(_FAILED)
        data = json.loads(body)
    except GitHubError:
        raise
    except Exception as exc:   # requests/urllib3/socket errors and invalid JSON
        logger.info('GitHub request failed: %s', type(exc).__name__)
        raise GitHubError(_FAILED) from exc
    if not isinstance(data, list):
        raise GitHubError(_FAILED)
    return [repo for item in data if (repo := _parse(item, username))]


def _text(value, limit):
    return clean_text(value, limit) if isinstance(value, str) else ''


def _http_url(value):
    """`value` as a storable http(s) URL, or ''."""
    url = value.strip() if isinstance(value, str) else ''
    if not url:
        return ''
    if '://' not in url:
        url = f'https://{url}'
    if len(url) > MAX_URL:
        return ''
    try:
        rules.validate_http_url(url)
    except ValidationError:
        return ''
    return url


def _parse(item, username):
    if not isinstance(item, dict) or item.get('fork') is not False or item.get('private'):
        return None
    repo_id, name = item.get('id'), _text(item.get('name'), MAX_NAME)
    if type(repo_id) is not int or not 0 < repo_id < 2 ** 63 or not name:
        return None
    url = _http_url(item.get('html_url'))
    if not url.startswith('https://github.com/'):
        url = _http_url(f'https://github.com/{username}/{name}')
    topics = item.get('topics') if isinstance(item.get('topics'), list) else []
    tools = []
    for value in [item.get('language'), *topics]:
        tool = _text(value, 50)
        if tool and tool.lower() not in (t.lower() for t in tools):
            tools.append(tool)
    try:
        created = datetime.date.fromisoformat(str(item.get('created_at'))[:10])
    except ValueError:
        created = timezone.now().date()
    return Repo(
        id=repo_id, name=name,
        description=_text(item.get('description'), rules.TEXT_MAX),
        tools=', '.join(tools)[:rules.TEXT_MAX] or 'Git',
        url=url, homepage=_http_url(item.get('homepage')), created=created)


def imported_ids(profile):
    return set(profile.projects.exclude(github_repo_id=None).values_list('github_repo_id', flat=True))


@dataclass
class ImportResult:
    created: int = 0
    skipped: int = 0     # already imported
    over_cap: int = 0


@transaction.atomic
def import_repos(profile, repos):
    """Create projects for `repos`, skipping imported ones and stopping at the project cap."""
    # Lock the profile row so parallel imports cannot pass the cap or duplicate a repository.
    Profile.objects.select_for_update().get(pk=profile.pk)
    result = ImportResult()
    existing = imported_ids(profile)
    siblings = Project.objects.filter(profile=profile)
    room = rules.MAX_ITEMS['project'] - siblings.count()
    position = ordering.next_position(siblings)
    for repo in repos:
        if repo.id in existing:
            result.skipped += 1
        elif result.created >= room:
            result.over_cap += 1
        else:
            Project.objects.create(
                profile=profile, github_repo_id=repo.id, title=repo.name, description=repo.description or f'{repo.name} (imported from GitHub)'[:rules.TEXT_MAX],
                tools_used=repo.tools, repository_url=repo.url or None, live_url=repo.homepage or None,
                start_date=repo.created, position=position)
            existing.add(repo.id)
            position += 1
            result.created += 1
    return result
