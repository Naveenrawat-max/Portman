import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods

from .models import Profile

logger = logging.getLogger(__name__)

# --- Helpers ---
def get_user_profile(user):
    # The post_save signal guarantees a profile; this is a safe accessor.
    return user.profile

def get_profile_picture(user):
    # If you use Django's media storage, adjust this as needed
    if user.profile.profile_picture:
        return user.profile.profile_picture.url
    return "/static/default-profile.png"

# --- Public Pages ---
def home(request):
    profiles = Profile.objects.select_related('user').filter(
        user__is_staff=False, user__is_superuser=False, user__is_active=True, visibility='open')
    return render(request, 'index.html', {'profiles': profiles})

def user_details(request, user_id):
    profile = get_object_or_404(Profile, pk=user_id, user__is_active=True)
    is_owner = request.user.is_authenticated and request.user.pk == profile.user_id
    if profile.visibility != 'open' and not is_owner:
        raise Http404
    return render(request, 'dashboard.html', {'profile': profile, 'public': not is_owner})

# --- Contact Info ---
@login_required
@csrf_protect
@require_http_methods(["POST"])
def edit_contact_info(request):
    profile = get_user_profile(request.user)
    phone_number = request.POST.get('phone_number')
    location = request.POST.get('location')
    if phone_number:
        profile.phone_number = phone_number
    if location:
        profile.location = location
    profile.save()
    messages.success(request, 'Contact information updated successfully!')
    return redirect('dashboard')

# --- PDF Export ---
@login_required
def export_resume_pdf(request):
    # This is handled client-side with html2pdf.js
    return redirect('dashboard')