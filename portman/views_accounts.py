"""Sign-up, email verification, login, password reset and account deletion."""
import logging
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import IntegrityError
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse_lazy
from django.views.decorators.http import require_http_methods
from django.views.generic import FormView, TemplateView

from .forms import DeleteAccountForm, LoginForm, ResendVerificationForm, SignUpForm
from .services import accounts, ratelimit, verification


logger = logging.getLogger(__name__)


class RateLimitedMixin:
    """Answer POSTs with 429 once an IP has used up its attempts."""
    rate_key = None

    def dispatch(self, request, *args, **kwargs):
        if request.method == 'POST' and not ratelimit.hit(request, self.rate_key):
            return too_many_requests(request)
        return super().dispatch(request, *args, **kwargs)


def too_many_requests(request):
    html = render_to_string('rate_limited.html', request=request)
    response = HttpResponse(html, status=429)
    response['Retry-After'] = str(ratelimit.DEFAULT_WINDOW)
    return response


class RegisterView(RateLimitedMixin, FormView):
    rate_key = 'signup'
    form_class = SignUpForm
    template_name = 'registration/register.html'
    success_url = reverse_lazy('verify_sent')

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('dashboard')
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            user = accounts.create_inactive_account(
                data['name'], data['username'], data['email'], data['password1'])
        except IntegrityError:
            # Someone registered the same username or email a moment ago.
            form.add_error(None, 'That username or email is already registered.')
            return self.form_invalid(form)
        try:
            verification.send_verification_email(user)
        except Exception:
            logger.exception('Could not send verification email to user %s', user.pk)
            messages.warning(
                self.request,
                "Your account was created but we couldn't send the verification email. "
                'Use "Send it again" below to retry.')
        return super().form_valid(form)


class VerifySentView(TemplateView):
    template_name = 'registration/verify_sent.html'


def verify_email(request, token):
    try:
        user = verification.read_token(token)
    except verification.VerificationError as exc:
        return render(request, 'registration/verify_failed.html', {'code': exc.code}, status=400)
    if not user.profile.email_verified:
        verification.mark_verified(user)
    messages.success(request, 'Email verified. You can sign in now.')
    return redirect('login')


RESEND_PER_ADDRESS = 3
RESEND_WINDOW = 3600


class ResendVerificationView(RateLimitedMixin, FormView):
    rate_key = 'verify-resend'
    form_class = ResendVerificationForm
    template_name = 'registration/verify_resend.html'

    def form_valid(self, form):
        # Same answer whether or not the address exists, so it cannot be probed.
        email = form.cleaned_data['email']
        user = User.objects.filter(email__iexact=email).first()
        # At most a few mails an hour to one address, however many IPs ask (same answer either way).
        within_limit = ratelimit.hit_identifier(
            'verify-mail', email, RESEND_PER_ADDRESS, RESEND_WINDOW)
        if user and within_limit and accounts.is_unverified(user):
            try:
                verification.send_verification_email(user)
            except Exception:
                # Same answer either way so the failure does not reveal the address exists.
                logger.exception('Could not resend verification email to user %s', user.pk)
        return render(self.request, 'registration/verify_resend.html', {'sent': True})


LOGIN_NAME_LIMIT = 20      # failed-or-not attempts per login name per hour, across all IPs
LOGIN_NAME_WINDOW = 3600


class LoginView(RateLimitedMixin, auth_views.LoginView):
    rate_key = 'login'

    def dispatch(self, request, *args, **kwargs):
        if request.method == 'POST' and not ratelimit.hit_identifier(
                'login', request.POST.get('username', ''), LOGIN_NAME_LIMIT, LOGIN_NAME_WINDOW):
            return too_many_requests(request)
        return super().dispatch(request, *args, **kwargs)
    authentication_form = LoginForm
    redirect_authenticated_user = True


class PasswordResetView(RateLimitedMixin, auth_views.PasswordResetView):
    rate_key = 'password-reset'
    template_name = 'registration/forget_pass.html'
    email_template_name = 'registration/password_reset_email.txt'
    subject_template_name = 'registration/password_reset_subject.txt'
    success_url = reverse_lazy('password_reset_done')

    def form_valid(self, form):
        # Links in mail come from SITE_URL, never from the request's Host header.
        site = urlsplit(settings.SITE_URL)
        self.extra_email_context = {'protocol': site.scheme, 'domain': site.netloc}
        return super().form_valid(form)


@login_required
@require_http_methods(['GET', 'POST'])
def delete_account(request):
    if request.method == 'POST' and not ratelimit.hit(request, 'delete'):
        return too_many_requests(request)
    form = DeleteAccountForm(request.user, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = request.user
        logout(request)
        accounts.delete_account(user)
        messages.success(request, 'Your account and all its data have been deleted.')
        return redirect('home')
    return render(request, 'registration/delete_account.html', {'form': form})
