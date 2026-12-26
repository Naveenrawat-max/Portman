"""Dashboard Share flow: create, edit, re-time and turn off private share links (owner only)."""
import segno
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .services.profiles import get_user_profile
from .forms_share import ExpiryForm, LinkDetailsForm
from .models import Profile, ShareLink
from .services import sharing


def _link_url(request, profile, key=None):
    path = reverse('public_profile', args=[profile.username])
    return request.build_absolute_uri(path + (f'?k={key}' if key else ''))


def qr_svg(url):
    return segno.make(url, error='m').svg_inline(scale=4, border=2, dark='#0e7490', light='#ffffff')


def _expiry_or_message(request):
    form = ExpiryForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Choose how long the link should work.')
        return None, False
    try:
        return sharing.expiry_from_choice(
            form.cleaned_data['expiry'], form.cleaned_data['custom_date'], timezone.now()), True
    except ValueError as exc:
        messages.error(request, str(exc))
        return None, False


def _details_or_message(request, profile):
    form = LinkDetailsForm(request.POST, profile=profile)
    if form.is_valid():
        return form.cleaned_data
    messages.error(request, 'The label can be at most 80 characters.' if 'label' in form.errors
                   else 'Pick projects from your own list.')
    return None


def _link_row(request, profile, link, now):
    url = _link_url(request, profile, link.key)
    selected = list(link.projects.all())
    return {'obj': link, 'url': url, 'preview_url': f'{url}&preview=1', 'usable': link.is_usable(now),
            'expired': link.is_expired(now), 'projects': selected, 'selected_ids': {p.pk for p in selected}}


@login_required
@never_cache
def share(request):
    profile = get_user_profile(request.user)
    now = timezone.now()
    links = [_link_row(request, profile, link, now)
             for link in profile.share_links.filter(active=True).prefetch_related('projects')]
    public_url = _link_url(request, profile)
    return render(request, 'dashboard/share.html', {
        'profile': profile, 'links': links, 'projects': profile.projects.all(), 'public_url': public_url, 'qr': qr_svg(public_url),
        'choices': sharing.EXPIRY_CHOICES, 'max_links': sharing.MAX_ACTIVE_LINKS})


@login_required
@require_POST
def share_create(request):
    profile = get_user_profile(request.user)
    if profile.locked_by_admin:
        messages.error(request, 'This profile was hidden after a review, so links cannot be created.')
        return redirect('share')
    expires_at, ok = _expiry_or_message(request)
    if not ok:
        return redirect('share')
    details = _details_or_message(request, profile)
    if details is None:
        return redirect('share')
    with transaction.atomic():
        # Lock the profile row so parallel requests cannot all pass the count check.
        Profile.objects.select_for_update().get(pk=profile.pk)
        if sharing.active_count(profile) >= sharing.MAX_ACTIVE_LINKS:
            messages.error(request, f'You can have at most {sharing.MAX_ACTIVE_LINKS} active links. Turn one off first.')
            return redirect('share')
        sharing.create_link(profile, expires_at, details['label'], details['projects'])
    messages.success(request, 'Share link created.')
    return redirect('share')


def _own_link(request, pk):
    return get_object_or_404(ShareLink, pk=pk, profile=get_user_profile(request.user), active=True)


@login_required
@require_POST
def share_update(request, pk):
    link = _own_link(request, pk)
    expires_at, ok = _expiry_or_message(request)
    if ok:
        link.expires_at = expires_at
        link.save(update_fields=['expires_at'])
        messages.success(request, 'Link expiry updated.')
    return redirect('share')


@login_required
@require_POST
def share_details(request, pk):
    link = _own_link(request, pk)
    details = _details_or_message(request, link.profile)
    if details is not None:
        sharing.update_details(link, details['label'], details['projects'])
        messages.success(request, 'Link updated.')
    return redirect('share')


@login_required
@require_POST
def share_disable(request, pk):
    link = _own_link(request, pk)
    link.active = False
    link.save(update_fields=['active'])
    messages.success(request, 'Link turned off.')
    return redirect('share')
