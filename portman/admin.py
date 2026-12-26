from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.contrib.auth.models import User
from .models import (
    Language, LinkPreview, Profile, WorkExperience, Skill, Certification, Project, Report, UsernameRedirect,
    Achievement, Publication, ToolTechnology, Education
)
from .services import moderation
from .services.images import PROFILE_DIMENSION, process_image


class ProfileAdminForm(forms.ModelForm):
    """Photos set here get the same checks, resizing and random name as the owner's uploads."""

    def clean_profile_picture(self):
        picture = self.cleaned_data.get('profile_picture')
        if isinstance(picture, UploadedFile):
            return process_image(picture, PROFILE_DIMENSION)
        return picture

# Inline editing for related models

# Profile Inline admin allows editing of the Profile model within the User admin page
class ProfileInline(admin.StackedInline):
    model = Profile  # Model to inline
    form = ProfileAdminForm
    can_delete = False  # Prevent deletion from inline view
    readonly_fields = ('suspended',)
    verbose_name_plural = "Profile"  # Plural name for the inline

# Skill Inline admin allows editing of the Skill model within the User admin page
class SkillInline(admin.StackedInline):
    model = Skill  # Model to inline
    exclude = ('projects',)  # picked by the owner; admin would offer everyone's projects
    extra = 1  # Display 2 empty rows for adding new skills

class LanguageInline(admin.StackedInline):
    model = Language
    extra = 1

class CertificationInline(admin.StackedInline):
    model= Certification
    extra=1


# Register your models here
# Education Inline admin allows editing of Education records within the User admin page
class EducationInline(admin.StackedInline):
    model = Education  # Model to inline
    extra = 1  # Display 1 extra row for adding new education entries
    verbose_name_plural = "Education"  # Plural name for the inline

# Work Experience Inline admin allows editing of WorkExperience records within the User admin page
class WorkExperienceInline(admin.StackedInline):    
    model = WorkExperience  # Model to inline
    extra = 1  # Display 1 extra row for adding new work experience entries
    verbose_name_plural = "Work Experience"  # Plural name for the inline

# Project Inline admin allows editing of Project records within the User admin page
class ProjectInline(admin.StackedInline):
    model = Project  # Model to inline
    extra = 1  # Display 1 extra row for adding new projects
    verbose_name_plural = "Projects"  # Plural name for the inline

class UniqueEmailUserChangeForm(UserChangeForm):
    """The database refuses duplicate emails; say so in the form instead of a 500."""

    def clean_email(self):
        email = self.cleaned_data.get('email', '')
        if email and User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError('Another account already uses this email address.')
        return email


class CustomUserAdmin(UserAdmin):  # Extend UserAdmin properly
    form = UniqueEmailUserChangeForm
    inlines = (ProfileInline,)

    def get_inlines(self, request, obj):
        # A profile is created automatically with the user; the inline on the add page would
        # try to insert a second one.
        return self.inlines if obj else ()
    search_fields = UserAdmin.search_fields + ('email',)


admin.site.unregister(User)
admin.site.register(User, CustomUserAdmin)



@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    form = ProfileAdminForm
    list_display = ('username', 'user', 'visibility', 'locked_by_admin', 'email_verified', 'open_to_work')
    list_filter = ('visibility', 'locked_by_admin', 'email_verified', 'open_to_work')
    # Ticking this box would not deactivate the user; use the suspend and unsuspend actions.
    readonly_fields = ('suspended',)
    actions = ['hide_profiles', 'unlock_profiles', 'suspend_accounts', 'unsuspend_accounts']

    @admin.action(permissions=['change'], description='Hide selected profiles and lock them')
    def hide_profiles(self, request, queryset):
        for profile in queryset:
            moderation.hide_profile(profile)
        self.message_user(request, f'Hid and locked {queryset.count()} profile(s).')

    @admin.action(permissions=['change'], description='Unlock selected profiles (owner may reopen)')
    def unlock_profiles(self, request, queryset):
        for profile in queryset:
            moderation.unlock_profile(profile)
        self.message_user(request, f'Unlocked {queryset.count()} profile(s).')

    @admin.action(permissions=['change'], description='Suspend the accounts of selected profiles')
    def suspend_accounts(self, request, queryset):
        for profile in queryset.select_related('user'):
            moderation.suspend_user(profile.user)
        self.message_user(request, f'Suspended {queryset.count()} account(s).')

    @admin.action(permissions=['change'], description='Unsuspend the accounts of selected profiles')
    def unsuspend_accounts(self, request, queryset):
        done = sum(moderation.unsuspend_user(p.user) for p in queryset.select_related('user'))
        skipped = queryset.count() - done
        self.message_user(request, f'Unsuspended {done} account(s).')
        if skipped:
            self.message_user(request, f'{skipped} account(s) skipped: email never verified.',
                              messages.WARNING)
    search_fields = ('username', 'user__username', 'user__email', 'bio')
    inlines = [WorkExperienceInline, SkillInline, CertificationInline, ProjectInline, EducationInline, LanguageInline]


@admin.register(WorkExperience)
class WorkExperienceAdmin(admin.ModelAdmin):
    list_display = ('position', 'company_name', 'start_date', 'end_date', 'profile')
    search_fields = ('company_name', 'position', 'profile__user__username')
    list_filter = ('start_date', 'end_date')

@admin.register(Skill)
class SkillAdmin(admin.ModelAdmin):
    list_display = ('name', 'level', 'profile')
    search_fields = ('name', 'profile__user__username')
    list_filter = ('level',)
    exclude = ('projects',)

@admin.register(Language)
class LanguageAdmin(admin.ModelAdmin):
    list_display = ('name', 'level', 'profile')
    search_fields = ('name', 'profile__user__username')
    list_filter = ('level',)

@admin.register(Education)
class EducationAdmin(admin.ModelAdmin):
    list_display = ('school_name', 'degree', 'start_date', 'end_date', 'user_profile')
    search_fields = ('school_name', 'degree', 'user_profile__user__username')
    list_filter = ('start_date', 'end_date')


@admin.register(Certification)
class CertificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'organization', 'issue_date', 'expiration_date', 'profile')
    search_fields = ('title', 'organization', 'profile__user__username')
    list_filter = ('organization', 'issue_date')

@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ('title', 'start_date', 'end_date', 'profile')
    search_fields = ('title', 'tools_used', 'profile__user__username')
    list_filter = ('start_date', 'end_date')

@admin.register(Achievement)
class AchievementAdmin(admin.ModelAdmin):
    list_display = ('title', 'date', 'profile')
    search_fields = ('title', 'profile__user__username')
    list_filter = ('date',)

@admin.register(Publication)
class PublicationAdmin(admin.ModelAdmin):
    list_display = ('title', 'publication_date', 'profile')
    search_fields = ('title', 'profile__user__username')
    list_filter = ('publication_date',)

@admin.register(ToolTechnology)
class ToolTechnologyAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'profile')
    search_fields = ('name', 'category', 'profile__user__username')
    list_filter = ('category',)


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ('profile', 'reason', 'short_details', 'created_at', 'resolved')
    list_filter = ('resolved', 'reason')
    search_fields = ('profile__username', 'details')
    readonly_fields = ('profile', 'reason', 'details', 'created_at')
    actions = ['mark_resolved', 'hide_reported_profiles', 'suspend_reported_accounts']

    @admin.display(description='Details')
    def short_details(self, obj):
        return obj.details[:60]

    @admin.action(permissions=['change'], description='Mark selected reports resolved')
    def mark_resolved(self, request, queryset):
        self.message_user(request, f'Resolved {queryset.update(resolved=True)} report(s).')

    @admin.action(permissions=['change'], description='Hide reported profiles and lock them (resolves reports)')
    def hide_reported_profiles(self, request, queryset):
        for report in queryset.select_related('profile'):
            moderation.hide_profile(report.profile)
        self.message_user(request, f'Hid {queryset.update(resolved=True)} reported profile(s).')

    @admin.action(permissions=['change'], description='Suspend reported accounts (resolves reports)')
    def suspend_reported_accounts(self, request, queryset):
        for report in queryset.select_related('profile__user'):
            moderation.suspend_user(report.profile.user)
        self.message_user(request, f'Suspended accounts for {queryset.update(resolved=True)} report(s).')


@admin.register(UsernameRedirect)
class UsernameRedirectAdmin(admin.ModelAdmin):
    list_display = ('old_username', 'profile', 'expires_at')
    search_fields = ('old_username', 'profile__username')


@admin.register(LinkPreview)
class LinkPreviewAdmin(admin.ModelAdmin):
    """Cached link metadata: look, but do not edit. Reset a row to have it fetched again."""
    list_display = ('url', 'status', 'fetched_at', 'fail_count', 'next_refresh_at')
    list_filter = ('status',)
    search_fields = ('url', 'title')
    actions = ['reset_to_pending']

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request):
        return False

    @admin.action(description='Reset to pending (fetch again)')
    def reset_to_pending(self, request, queryset):
        count = queryset.update(status=LinkPreview.PENDING, fail_count=0, next_refresh_at=None)
        self.message_user(request, f'{count} link previews will be fetched again.')
