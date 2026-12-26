"""Public profile page, landing page and robots.txt. No sign-in required."""
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse, HttpResponsePermanentRedirect
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.views.decorators.http import require_safe

from .models import Profile
from .services import blur, views_counter, visibility
from .services.sections_public import job_preferences, portfolio_sections

NOINDEX = 'noindex, nofollow'


def _is_owner(viewer, profile):
    return viewer.is_authenticated and viewer.pk == profile.user_id


def _countable(request, viewer, profile, access):
    return request.method == 'GET' and not access.preview and not _is_owner(viewer, profile)


def _load_profile(username):
    return get_object_or_404(
        Profile.objects.select_related('user'), username=username, user__is_active=True)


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
        return HttpResponsePermanentRedirect(target)
    profile = _load_profile(username)
    viewer = getattr(request, 'user', AnonymousUser())
    access = visibility.decide(
        profile, viewer, request.GET.get('k', ''), request.GET.get('preview') == '1', timezone.now())
    context = {'profile': profile, 'access': access,
               'page_url': request.build_absolute_uri(f'/{profile.username}/')}
    if access.full:
        context['show_report'] = not _is_owner(viewer, profile) and not access.preview
        context['sections'] = portfolio_sections(profile)
        context['job_preferences'] = job_preferences(profile)
        context['display_name'] = profile.user.get_full_name() or profile.username
        if not access.noindex and profile.profile_picture:
            context['photo_abs'] = request.build_absolute_uri(profile.profile_picture.url)
        template = 'public/profile.html'
        if _countable(request, viewer, profile, access):
            views_counter.safe_record_view(profile, request)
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
