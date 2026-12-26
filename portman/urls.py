from django.urls import path
from . import views
from django.contrib.auth import views as auth_views
from django.views.generic import TemplateView
from . import views_accounts as accounts
from . import views_dashboard as dashboard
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
    
    path('', views.home, name='home'),
    
    # Profile builder (views_dashboard)
    path('dashboard/', dashboard.dashboard, name='dashboard'),
    path('dashboard/visibility/', dashboard.set_visibility, name='set_visibility'),
    path('dashboard/edit-profile/', dashboard.edit_profile, name='edit_profile'),
    path('dashboard/project-image/add/', dashboard.add_project_image, name='add_project_image'),
    path('dashboard/add-gallery-image/', dashboard.add_project_image, name='add_gallery_image'),
    path('dashboard/project-image/<int:pk>/delete/', dashboard.delete_project_image, name='delete_project_image'),
    path('dashboard/project-image/<int:pk>/move/', dashboard.move_project_image, name='move_project_image'),
    *section_urls(),
    path('dashboard/export-resume-pdf/', views.export_resume_pdf, name='export_resume_pdf'),

    path('dashboard/edit-contact-info/', views.edit_contact_info, name='edit_contact_info'),
    path('user/<int:user_id>/', views.user_details, name='user_details'),   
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
    path('privacy/', TemplateView.as_view(template_name='privacy.html'), name='privacy'),
    path('terms/', TemplateView.as_view(template_name='terms.html'), name='terms'),
]
