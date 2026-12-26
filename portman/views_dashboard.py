"""Owner-only profile builder views. Every view is login_required and scoped to request.user."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from . import validators as rules
from .services.profiles import get_user_profile
from .forms_builder import ProfileEditForm
from .models import Profile, Project, ProjectImage
from .sections import BY_KEY, SECTIONS
from .services import completeness, link_previews, ordering, ratelimit, views_counter
from .services.images import PROJECT_DIMENSION, process_image

UPLOAD_LIMIT = 30      # project images per user per hour
UPLOAD_WINDOW = 3600


def _profile(request):
    return get_user_profile(request.user)


def _owned(section, profile, pk):
    return get_object_or_404(section.model, pk=pk, **section.filter_kwargs(profile))


def _project_image(profile, pk):
    return get_object_or_404(ProjectImage, pk=pk, project__profile=profile)


# --- Dashboard page ---------------------------------------------------------
def _items(section, profile):
    items = section.items(profile)
    return list(items.prefetch_related('images') if section.key == 'project' else items)


@login_required
@never_cache
def dashboard(request):
    profile = _profile(request)
    now = timezone.now()
    sections = [(s, _items(s, profile)) for s in SECTIONS]
    previews = link_previews.previews_for(link_previews.urls_from(
        [profile] + [item for _, items in sections for item in items]))
    return render(request, 'dashboard/index.html', {
        'profile': profile,
        'previews': previews,
        'active_share_links': sum(1 for link in profile.share_links.all() if link.is_usable(now)),
        'completeness': completeness.compute(profile),
        'sections': sections,
        'max_images': rules.MAX_PROJECT_IMAGES,
        'views': views_counter.summary(profile),
    })


@login_required
@require_POST
def set_visibility(request):
    value = request.POST.get('visibility')
    if value not in dict(Profile.VISIBILITY_CHOICES):
        return HttpResponseBadRequest('Invalid visibility.')
    with transaction.atomic():
        # Lock the row and read it fresh: an admin lock that landed after this request
        # loaded its copy must still win.
        profile = Profile.objects.select_for_update().get(pk=_profile(request).pk)
        if value == 'open' and profile.locked_by_admin:
            messages.error(request, 'This profile was hidden after a review and cannot be opened. '
                           'Contact support to have it reviewed.')
            return redirect('dashboard')
        profile.visibility = value
        if value == 'open' and profile.first_published_at is None:
            profile.first_published_at = timezone.now()
        profile.save(update_fields=['visibility', 'first_published_at'])
    messages.success(request, 'Your profile is now open.' if value == 'open'
                     else 'Your profile is now hidden.')
    return redirect('dashboard')


# --- Profile details --------------------------------------------------------
@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def edit_profile(request):
    profile = _profile(request)
    old_picture = profile.profile_picture.name if profile.profile_picture else None
    initial = {'full_name': request.user.get_full_name()}
    form = ProfileEditForm(request.POST or None, request.FILES or None, instance=profile,
                           profile=profile, initial=initial)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            # Write only the columns on the form, under a row lock. A plain form.save() would
            # write every column from the copy loaded at the start of the request and undo an
            # admin lock, suspension or username change made in the meantime.
            Profile.objects.select_for_update().get(pk=profile.pk)
            obj = form.save(commit=False)
            obj.save(update_fields=[f for f in form._meta.fields if f != 'full_name'])
            _save_name(request.user, form.cleaned_data.get('full_name'))
            if old_picture and profile.profile_picture.name != old_picture:
                storage = profile.profile_picture.storage
                transaction.on_commit(lambda: storage.delete(old_picture))
        messages.success(request, 'Profile updated.')
        return redirect('dashboard')
    if request.method == 'POST':
        # An invalid form still assigned the uploaded picture to the instance; show the saved one.
        profile.refresh_from_db()
    return render(request, 'dashboard/profile_form.html', {'form': form, 'profile': profile})


def _save_name(user, full_name):
    if full_name is None:
        return
    first, _, last = full_name.strip().partition(' ')
    user.first_name, user.last_name = first, last.strip()
    user.save(update_fields=['first_name', 'last_name'])


# --- Generic list sections ---------------------------------------------------
def _form_page(request, section, form, title):
    return render(request, 'dashboard/section_form.html',
                  {'form': form, 'section': section, 'title': title, 'profile': _profile(request)})


@login_required
@require_http_methods(['GET', 'POST'])
def section_add(request, key):
    section, profile = BY_KEY[key], _profile(request)
    form = section.form(request.POST or None, profile=profile)
    siblings = section.model.objects.filter(**section.filter_kwargs(profile))
    if request.method == 'POST' and form.is_valid():
        try:
            rules.validate_item_count(siblings.count(), section.max_items, section.title.lower())
        except ValidationError as exc:
            form.add_error(None, exc)
            return _form_page(request, section, form, f'Add {section.label}')
        obj = form.save(commit=False)
        setattr(obj, section.owner_field, profile)
        setattr(obj, section.order_field, ordering.next_position(siblings, section.order_field))
        obj.save()
        form.save_m2m()
        messages.success(request, f'Added {section.label}.')
        return redirect('dashboard')
    return _form_page(request, section, form, f'Add {section.label}')


@login_required
@require_http_methods(['GET', 'POST'])
def section_edit(request, key, pk):
    section, profile = BY_KEY[key], _profile(request)
    obj = _owned(section, profile, pk)
    form = section.form(request.POST or None, instance=obj, profile=profile)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Updated {section.label}.')
        return redirect('dashboard')
    return _form_page(request, section, form, f'Edit {section.label}')


@login_required
@require_POST
def section_delete(request, key, pk):
    section = BY_KEY[key]
    _owned(section, _profile(request), pk).delete()
    messages.success(request, f'Removed {section.label}.')
    return redirect('dashboard')


@login_required
@require_POST
def section_move(request, key, pk):
    section, profile = BY_KEY[key], _profile(request)
    obj = _owned(section, profile, pk)
    direction = request.POST.get('direction')
    if direction not in ('up', 'down'):
        return HttpResponseBadRequest('Invalid direction.')
    siblings = section.model.objects.filter(**section.filter_kwargs(profile))
    ordering.move(obj, siblings, direction, section.order_field)
    return redirect('dashboard')


# --- Link previews ------------------------------------------------------------
REFRESH_LIMIT = 10
REFRESH_WINDOW = 3600


@login_required
@require_POST
def refresh_link_previews(request):
    """Re-queue previews for the signed-in user's own links (10 per hour)."""
    profile = _profile(request)
    if not ratelimit.hit_user(request.user.pk, 'link_preview_refresh', REFRESH_LIMIT, REFRESH_WINDOW):
        messages.error(request, 'Too many refreshes. Try again in an hour.')
    else:
        link_previews.requeue_for_profile(profile)
        messages.success(request, 'Refreshing your link previews. They appear here and on your portfolio in a minute or two.')
    return redirect('dashboard')


# --- Project images -----------------------------------------------------------
@login_required
@require_POST
def add_project_image(request):
    profile = _profile(request)
    if not ratelimit.hit_user(request.user.pk, 'image_upload', UPLOAD_LIMIT, UPLOAD_WINDOW):
        messages.error(request, 'Too many uploads. Try again in an hour.')
        return redirect('dashboard')
    project = get_object_or_404(Project, pk=_int_or_none(request.POST.get('project')), profile=profile)
    upload = request.FILES.get('image')
    try:
        if upload is None:
            raise ValidationError('Choose an image to upload.')
        rules.validate_image_count(project.images.count())
        image = process_image(upload, PROJECT_DIMENSION)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
        return redirect('dashboard')
    ProjectImage.objects.create(
        project=project, image=image, caption=request.POST.get('caption', '').replace('\x00', '')[:200],
        position=ordering.next_position(project.images.all()))
    messages.success(request, 'Image added.')
    return redirect('dashboard')


@login_required
@require_POST
def delete_project_image(request, pk):
    image = _project_image(_profile(request), pk)
    image.delete()
    messages.success(request, 'Image removed.')
    return redirect('dashboard')


@login_required
@require_POST
def move_project_image(request, pk):
    image = _project_image(_profile(request), pk)
    direction = request.POST.get('direction')
    if direction not in ('up', 'down'):
        return HttpResponseBadRequest('Invalid direction.')
    ordering.move(image, image.project.images.all(), direction)
    return redirect('dashboard')


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
