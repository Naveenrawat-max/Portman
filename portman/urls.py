from django.urls import path, re_path
from django.contrib.auth import views as auth_views
from . import views_accounts as accounts
from . import views_dashboard as dashboard
from . import views_public as public
from . import views_export as export
from . import views_github as github
from . import views_share as share
from . import views_reports as reports
from . import views_settings as settings_views
from . import views_keepalive as keepalive
from .sections import SECTIONS


def section_urls():
    """add_/edit_/delete_/move_<key> routes for every list section."""
    routes = []
    for s in SECTIONS:
        base = f'dashboard/{s.key.replace("_", "-")}/'
        extra = {'key': s.key}
        routes += [
            path(base + 'add/', dashboard.section_add, extra, name=f'add_{s.key}'),
            path(base + '<int:pk>/edit/', dashboard.section_edit, extra, name=f'edit_{s.key}'),
            path(base + '<int:pk>/delete/', dashboard.section_delete, extra, name=f'delete_{s.key}'),
            path(base + '<int:pk>/move/', dashboard.section_move, extra, name=f'move_{s.key}'),
        ]
    return routes


urlpatterns = [
    
    path('', public.home, name='home'),
    path('robots.txt', public.robots_txt, name='robots_txt'),
    path('tasks/keepalive', keepalive.keepalive, name='keepalive'),   # /healthz is middleware
    
    # Profile builder (views_dashboard)
    path('dashboard/', dashboard.dashboard, name='dashboard'),
    path('dashboard/visibility/', dashboard.set_visibility, name='set_visibility'),
    path('dashboard/edit-profile/', dashboard.edit_profile, name='edit_profile'),
    path('dashboard/project-image/add/', dashboard.add_project_image, name='add_project_image'),
    path('dashboard/project-image/<int:pk>/delete/', dashboard.delete_project_image, name='delete_project_image'),
    path('dashboard/project-image/<int:pk>/move/', dashboard.move_project_image, name='move_project_image'),
    path('dashboard/link-previews/refresh/', dashboard.refresh_link_previews, name='refresh_link_previews'),
    path('dashboard/github/', github.github_import_view, name='github_import'),
    path('dashboard/share/', share.share, name='share'),
    path('dashboard/share/create/', share.share_create, name='share_create'),
    path('dashboard/share/<int:pk>/update/', share.share_update, name='share_update'),
    path('dashboard/share/<int:pk>/details/', share.share_details, name='share_details'),
    path('dashboard/share/<int:pk>/disable/', share.share_disable, name='share_disable'),
    *section_urls(),
    path('dashboard/export-pdf/', export.export_pdf, name='export_pdf'),

    path('dashboard/account/', settings_views.account, name='account'),
    path('dashboard/account/password/', settings_views.change_password, name='account_password'),
    path('dashboard/account/email/', settings_views.change_email, name='account_email'),
    path('dashboard/account/email/<str:token>/', settings_views.confirm_email_change, name='confirm_email_change'),
    path('dashboard/account/username/', settings_views.change_username, name='account_username'),
    path('dashboard/export-data/', settings_views.export_data, name='export_data'),
    path('dashboard/delete-account/', accounts.delete_account, name='delete_account'),

    # Accounts
    path('register/', accounts.RegisterView.as_view(), name='register'),
    path('verify/sent/', accounts.VerifySentView.as_view(), name='verify_sent'),
    path('verify/resend/', accounts.ResendVerificationView.as_view(), name='verify_resend'),
    path('verify/<str:token>/', accounts.verify_email, name='verify_email'),
    path('login/', accounts.LoginView.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('login/forget_password/', accounts.PasswordResetView.as_view(), name='forget_password'),
    path('password-reset/done/', auth_views.PasswordResetDoneView.as_view(), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(), name='password_reset_confirm'),
    path('reset/done/', auth_views.PasswordResetCompleteView.as_view(), name='password_reset_complete'),

    # Static pages
    path('privacy/', public.legal_page('privacy.html'), name='privacy'),
    path('terms/', public.legal_page('terms.html'), name='terms'),

    re_path(r'^(?P<username>[A-Za-z0-9-]{3,30})/report/$', reports.report_profile, name='report_profile'),

    # Public profile: must stay last so it never shadows a real route.
    re_path(r'^(?P<username>[A-Za-z0-9-]{3,30})/$', public.public_profile, name='public_profile'),
]
