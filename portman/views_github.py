"""Import projects from a GitHub account. Owner only; nothing is fetched until the user asks."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from . import validators as rules
from .forms_github import GitHubUsernameForm
from .services import github_import, ratelimit
from .services.profiles import get_user_profile

FETCH_LIMIT = 10          # GitHub listings per user per hour
FETCH_WINDOW = 3600
LISTING_TTL = 600         # reuse a listing when the user ticks boxes and submits


def _listing(user, username):
    """The user's recent listing of `username`, else a fresh (rate-limited) one."""
    key = f'github_repos_{user.pk}'
    cached = cache.get(key)
    if cached and cached[0] == username.lower():
        return cached[1]
    if not ratelimit.hit_user(user.pk, 'github_import', FETCH_LIMIT, FETCH_WINDOW):
        raise github_import.GitHubError('Too many GitHub look-ups. Try again in an hour.')
    repos = github_import.fetch_repos(username)
    cache.set(key, (username.lower(), repos), LISTING_TTL)
    return repos


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def github_import_view(request):
    profile = get_user_profile(request.user)
    if request.method == 'POST':
        return _import(request, profile)
    repos, error, username = None, '', ''
    if 'username' in request.GET:
        form = GitHubUsernameForm(request.GET)
        if form.is_valid():
            username = form.cleaned_data['username']
            try:
                repos = _listing(request.user, username)
            except github_import.GitHubError as exc:
                error = str(exc)
    else:
        form = GitHubUsernameForm(initial={'username': github_import.parse_username(profile.github)})
    if repos is not None:
        imported = github_import.imported_ids(profile)
        for repo in repos:
            repo.imported = repo.id in imported
    count = profile.projects.count()
    limit = rules.MAX_ITEMS['project']
    return render(request, 'dashboard/github_import.html', {
        'profile': profile, 'form': form, 'username': username, 'repos': repos, 'error': error,
        'project_count': count, 'max_projects': limit, 'remaining': max(0, limit - count)})


def _import(request, profile):
    form = GitHubUsernameForm(request.POST)
    if not form.is_valid():
        messages.error(request, ' '.join(form.errors['username']))
        return redirect('github_import')
    try:
        repos = _listing(request.user, form.cleaned_data['username'])
    except github_import.GitHubError as exc:
        messages.error(request, str(exc))
        return redirect('github_import')
    # Only ids are taken from the browser; every value comes from GitHub's own listing.
    wanted = set(request.POST.getlist('repo'))
    chosen = [repo for repo in repos if str(repo.id) in wanted]
    if not chosen:
        messages.error(request, 'Choose at least one repository to import.')
        return redirect('github_import')
    result = github_import.import_repos(profile, chosen)
    if result.created:
        messages.success(request, f'Projects imported from GitHub: {result.created}.')
    if result.skipped:
        messages.info(request, f'Skipped because already imported: {result.skipped}.')
    if result.over_cap:
        messages.error(request, f'You can add at most {rules.MAX_ITEMS["project"]} projects; '
                                f'not imported: {result.over_cap}.')
    return redirect('dashboard')
