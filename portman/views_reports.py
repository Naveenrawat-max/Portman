"""Public report form: anyone may report a profile, no sign-in needed."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from .forms import ReportForm
from .models import Profile
from .services import ratelimit
from .views_accounts import too_many_requests


@require_POST
def report_profile(request, username):
    profile = get_object_or_404(Profile, username=username.lower(), user__is_active=True)
    if not ratelimit.hit(request, 'report'):
        return too_many_requests(request)
    form = ReportForm(request.POST)
    if form.is_valid():
        form.save(profile)
        messages.success(request, 'Thanks. Your report was sent to the Portman team.')
    else:
        messages.error(request, 'Please choose a reason (details: 300 characters at most).')
    return redirect('public_profile', username=profile.username)
