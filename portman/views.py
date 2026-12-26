import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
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