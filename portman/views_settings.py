"""Account settings: password, email and username changes (owner only)."""
import json

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .forms import AccountPasswordForm, EmailChangeForm, UsernameChangeForm
from .services import email_change, ratelimit, username_change
from .services import export_data as export_service
from .services.verification import VerificationError
from .views_accounts import too_many_requests


def _render(request, forms, status=200):
    context = {'profile': request.user.profile, 'password_form': forms['password'],
               'email_form': forms['email'], 'username_form': forms['username']}
    return render(request, 'dashboard/account.html', context, status=status)


def _blank_forms(user):
    return {'password': AccountPasswordForm(user), 'email': EmailChangeForm(user),
            'username': UsernameChangeForm(user)}


@login_required
@never_cache
@require_GET
def account(request):
    return _render(request, _blank_forms(request.user))


def _guard(request, key):
    return None if ratelimit.hit(request, key) else too_many_requests(request)


@login_required
@require_POST
def change_password(request):
    if (blocked := _guard(request, 'account_password')):
        return blocked
    form = AccountPasswordForm(request.user, request.POST)
    if not form.is_valid():
        return _render(request, {**_blank_forms(request.user), 'password': form})
    form.save()
    update_session_auth_hash(request, form.user)  # keep this session signed in
    messages.success(request, 'Password changed.')
    return redirect('account')


@login_required
@require_POST
def change_email(request):
    if (blocked := _guard(request, 'account_email')):
        return blocked
    form = EmailChangeForm(request.user, request.POST)
    if not form.is_valid():
        return _render(request, {**_blank_forms(request.user), 'email': form})
    email_change.send_change_email(request.user, form.cleaned_data['email'])
    messages.success(request, f'We sent a confirmation link to {form.cleaned_data["email"]}. '
                              'Your email changes after you click it.')
    return redirect('account')


@login_required
@require_POST
def change_username(request):
    if (blocked := _guard(request, 'account_username')):
        return blocked
    form = UsernameChangeForm(request.user, request.POST)
    if not form.is_valid():
        return _render(request, {**_blank_forms(request.user), 'username': form})
    try:
        new = username_change.change_username(request.user, form.cleaned_data['username'])
    except username_change.UsernameChangeError as exc:
        form.add_error('username', str(exc))
        return _render(request, {**_blank_forms(request.user), 'username': form})
    messages.success(request, f'Your username is now {new}.')
    return redirect('account')


@require_GET
def confirm_email_change(request, token):
    """Reached from the link mailed to the new address; the signed token is the credential."""
    try:
        user, new_email = email_change.read_token(token)
    except VerificationError as exc:
        return render(request, 'registration/email_change_failed.html', {'code': exc.code}, status=400)
    email_change.apply_change(user, new_email)
    messages.success(request, 'Your email was updated.')
    return redirect('account' if request.user.is_authenticated else 'login')


EXPORT_LIMIT, EXPORT_WINDOW = 5, 3600


@login_required
@never_cache
@require_GET
def export_data(request):
    if not ratelimit.hit_user(request.user.pk, 'export_data', EXPORT_LIMIT, EXPORT_WINDOW):
        return too_many_requests(request)
    payload = json.dumps(export_service.build(request.user), cls=DjangoJSONEncoder, indent=2)
    response = HttpResponse(payload, content_type='application/json')
    response['Content-Disposition'] = f'attachment; filename="{request.user.profile.username}-portman-data.json"'
    response['Cache-Control'] = 'private, no-store'
    return response
