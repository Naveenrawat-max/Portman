"""Public profile page, landing page and robots.txt. No sign-in required."""
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.http import Http404, HttpResponse, HttpResponsePermanentRedirect
from django.shortcuts import render
from django.utils import timezone
from django.utils.cache import add_never_cache_headers, patch_cache_control
from django.views.decorators.http import require_safe

from .models import Profile
from .services import blur, link_previews, sharing, username_change, views_counter, visibility
from .services.sections_public import job_preferences, portfolio_sections

NOINDEX = 'noindex, nofollow'


def _is_owner(viewer, profile):
    return viewer.is_authenticated and viewer.pk == profile.user_id


def _countable(request, viewer, profile, access):
    return request.method == 'GET' and not access.preview and not _is_owner(viewer, profile)


def _redirect(request, target):
    """Permanent redirect, but cached briefly so a returning old name cannot loop for months."""
    response = HttpResponsePermanentRedirect(target)
    patch_cache_control(response, max_age=3600, private=True)
    if request.GET.get('k'):
        response['Referrer-Policy'] = 'no-referrer'
    return response


def _old_username_redirect(request, username):
    """301 from an old username to the current one while the redirect is active."""
    old = username_change.find_redirect(username)
    if old is None or not old.profile.user.is_active:
        raise Http404
    query = request.META.get('QUERY_STRING')
    return _redirect(request, f'/{old.profile.username}/' + (f'?{query}' if query else ''))


def _apply_headers(response, access):
    if access.noindex:
        response['X-Robots-Tag'] = NOINDEX
    if access.via_key or access.key_attempted:
        response['Referrer-Policy'] = 'no-referrer'
    if access.private_cache:
        add_never_cache_headers(response)
        response['Cache-Control'] = 'private, no-store'
    return response


@require_safe
def public_profile(request, username):
    if username != username.lower():
        query = request.META.get('QUERY_STRING')
        target = f'/{username.lower()}/' + (f'?{query}' if query else '')
        return _redirect(request, target)
    profile = Profile.objects.select_related('user').filter(username=username, user__is_active=True).first()
    if profile is None:
        return _old_username_redirect(request, username)
    viewer = getattr(request, 'user', AnonymousUser())
    access = visibility.decide(
        profile, viewer, request.GET.get('k', ''), request.GET.get('preview') == '1', timezone.now())
    context = {'profile': profile, 'access': access,
               'page_url': request.build_absolute_uri(f'/{profile.username}/')}
    if access.full:
        context['show_report'] = not _is_owner(viewer, profile) and not access.preview
        narrowing = access.link or access.expired_link
        limit = sharing.selected_project_ids(narrowing) if narrowing else None
        context['sections'] = portfolio_sections(profile, limit)
        # Projects on this page; anything that points at a project (skill proof) must stay within it.
        context['visible_project_ids'] = {
            item.pk for key, _, items in context['sections']
            if key in ('featured_projects', 'projects') for item in items}
        context['links'] = list(profile.links.all())
        context['previews'] = link_previews.previews_for(link_previews.urls_from(
            [profile, *context['links'], *(i for _, _, items in context['sections'] for i in items)]))
        context['job_preferences'] = job_preferences(profile)
        context['display_name'] = profile.user.get_full_name() or profile.username
        if not access.noindex and profile.profile_picture:
            context['photo_abs'] = request.build_absolute_uri(profile.profile_picture.url)
        template = 'public/profile.html'
        if _countable(request, viewer, profile, access):
            views_counter.safe_record_view(profile, request)
            if access.link:
                views_counter.safe_record_open(access.link, request)
    else:
        context['blurred_photo'] = blur.blurred_data_uri(profile)
        template = 'public/hidden.html'
    return _apply_headers(render(request, template, context), access)


def home(request):
    return render(request, 'index.html')


@require_safe
def robots_txt(request):
    lines = ['User-agent: *', 'Disallow: /dashboard/', 'Disallow: /admin/', 'Disallow: /login/',
             'Disallow: /register/', 'Disallow: /verify/', 'Disallow: /reset/', 'Allow: /', '']
    return HttpResponse('\n'.join(lines), content_type='text/plain')


def legal_page(template_name):
    """Privacy and terms pages; they show the CONTACT_EMAIL setting read at request time."""
    def view(request):
        return render(request, template_name, {'CONTACT_EMAIL': settings.CONTACT_EMAIL})
    return view
