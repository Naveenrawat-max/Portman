import uuid
import secrets

from django.db import models
from django.utils import timezone
from django.contrib.auth.models import User

from .validators import (
    validate_bio, validate_headline, validate_http_url, validate_long_text, validate_salary, validate_username,
    validate_years_experience)

class Profile(models.Model):
    VISIBILITY_CHOICES = [('hidden', 'Hidden'), ('open', 'Open')]
    REMOTE_CHOICES = [('onsite', 'On-site'), ('hybrid', 'Hybrid'), ('remote', 'Remote'), ('any', 'Any')]

    user = models.OneToOneField(User, on_delete=models.CASCADE)
    username = models.CharField(
        max_length=30, unique=True, validators=[validate_username],
        help_text="Public URL name: 3-30 lowercase letters, numbers or hyphens")
    email_verified = models.BooleanField(default=False)
    consent_at = models.DateTimeField(null=True, blank=True)
    visibility = models.CharField(max_length=10, choices=VISIBILITY_CHOICES, default='hidden')
    headline = models.CharField(max_length=120, blank=True, validators=[validate_headline])
    years_experience = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[validate_years_experience])
    open_to_work = models.BooleanField(default=False)
    preferred_locations = models.CharField(max_length=255, blank=True)
    remote_preference = models.CharField(max_length=10, choices=REMOTE_CHOICES, default='any')
    expected_salary = models.PositiveIntegerField(null=True, blank=True, validators=[validate_salary])
    salary_currency = models.CharField(max_length=3, default='USD')
    show_salary = models.BooleanField(default=False)
    phone_number = models.CharField(max_length=15, blank=True, null=True)
    location = models.CharField(max_length=100, blank=True, null=True)
    bio = models.TextField(blank=True, help_text="Brief description about yourself", validators=[validate_bio])
    profile_picture = models.ImageField(upload_to="profiles/", blank=True, null=True)
    website = models.URLField(blank=True, null=True)
    linkedin = models.URLField(blank=True, null=True)
    github = models.URLField(blank=True, null=True)
    # Set by an admin: the owner cannot reopen the profile until it is cleared.
    locked_by_admin = models.BooleanField(default=False)
    suspended = models.BooleanField(default=False)   # admin suspension; verification never undoes it
    username_changed_at = models.DateTimeField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    first_published_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.username


class WorkExperience(models.Model):
    EMPLOYMENT_CHOICES = [
        ('full_time', 'Full-time'), ('part_time', 'Part-time'), ('contract', 'Contract'),
        ('internship', 'Internship'), ('freelance', 'Freelance')]
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="work_experiences")
    company_name = models.CharField(max_length=255)
    position = models.CharField(max_length=255)
    start_date = models.DateField()
    end_date = models.DateField(blank=True, null=True)
    description = models.TextField(blank=True, validators=[validate_long_text])
    employment_type = models.CharField(max_length=20, choices=EMPLOYMENT_CHOICES, default='full_time')
    location = models.CharField(max_length=100, blank=True)
    is_current = models.BooleanField(default=False)
    # `position` is the job title here, so the display order lives in sort_order.
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['sort_order', 'pk']

    def __str__(self):
        return f"{self.position} at {self.company_name}"


class Skill(models.Model):
    name = models.CharField(max_length=100)
    level = models.CharField(
        max_length=50,
        choices=[
            ('Beginner', 'Beginner'),
            ('Intermediate', 'Intermediate'),
            ('Advanced', 'Advanced'),
            ('Expert', 'Expert'),
        ]
    )
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="skills")
    # Proof: projects of the same profile that show this skill (enforced in signals).
    projects = models.ManyToManyField('Project', blank=True, related_name="skills")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['position', 'pk']

    def __str__(self):
        return f"{self.name} ({self.level})"

# Education model to store educational background
class Education(models.Model):
    user_profile = models.ForeignKey(Profile, related_name='education', on_delete=models.CASCADE)
    school_name = models.CharField(max_length=200)
    degree = models.CharField(max_length=100)
    start_date = models.PositiveIntegerField()
    end_date = models.PositiveIntegerField()
    description = models.TextField(blank=True, null=True, validators=[validate_long_text])
    field_of_study = models.CharField(max_length=150, blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['position', 'pk']

    def __str__(self):
        return f"{self.degree} at {self.school_name}"


class Certification(models.Model):
    title = models.CharField(max_length=255)
    organization = models.CharField(max_length=255)
    issue_date = models.DateField()
    expiration_date = models.DateField(blank=True, null=True)
    credential_url = models.URLField(blank=True)
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="certifications")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['position', 'pk']

    def __str__(self):
        return f"{self.title} by {self.organization}"


class Project(models.Model):
    title = models.CharField(max_length=255)
    description = models.TextField(validators=[validate_long_text])
    tools_used = models.TextField(
        help_text="Comma-separated list of tools/technologies", validators=[validate_long_text])
    start_date = models.DateField()
    end_date = models.DateField(blank=True, null=True)
    live_url= models.URLField(blank=True, null=True, help_text="Link to the live version of the project")
    repository_url = models.URLField(blank=True, null=True, help_text="Link to the project's source code")
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="projects")
    role = models.CharField(max_length=150, blank=True)
    featured = models.BooleanField(default=False)
    position = models.PositiveIntegerField(default=0)
    problem = models.TextField(blank=True, validators=[validate_long_text])
    approach = models.TextField(blank=True, validators=[validate_long_text])
    outcome = models.TextField(blank=True, validators=[validate_long_text])
    video_url = models.URLField(blank=True, validators=[validate_http_url], help_text="Link to a demo video")
    github_repo_id = models.BigIntegerField(null=True, blank=True, editable=False)   # set by the GitHub import

    class Meta:
        ordering = ['position', 'pk']
        constraints = [models.UniqueConstraint(
            fields=['profile', 'github_repo_id'], condition=models.Q(github_repo_id__isnull=False),
            name='unique_github_repo_per_profile')]

    def __str__(self):
        return self.title


class ProjectImage(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="projects/")
    caption = models.CharField(max_length=200, blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['position', 'pk']

    def __str__(self):
        return f"Image for {self.project_id}"


class Achievement(models.Model):
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, validators=[validate_long_text])
    date = models.DateField()
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="achievements")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['position', 'pk']

    def __str__(self):
        return self.title


class Publication(models.Model):
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="publications")
    title = models.CharField(max_length=255)
    description = models.TextField(
        blank=True, help_text="Brief description of the publication", validators=[validate_long_text])
    publication_date = models.DateField()
    link = models.URLField(blank=True, null=True, help_text="Link to the publication (if available)")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['position', 'pk']

    def __str__(self):
        return self.title


class ToolTechnology(models.Model):
    name = models.CharField(max_length=255)
    category = models.CharField(
        max_length=50,
        choices=[
            ('Programming Language', 'Programming Language'),
            ('Framework', 'Framework'),
            ('Tool', 'Tool'),
            ('Other', 'Other'),
        ]
    )
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="tools")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['position', 'pk']

    def __str__(self):
        return f"{self.name} ({self.category})"


class CustomLink(models.Model):
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="links")
    label = models.CharField(max_length=50)
    url = models.URLField()
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['position', 'pk']

    def __str__(self):
        return f"{self.label} ({self.url})"


class Language(models.Model):
    LEVEL_CHOICES = [('basic', 'Basic'), ('conversational', 'Conversational'),
                     ('fluent', 'Fluent'), ('native', 'Native')]
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="languages")
    name = models.CharField(max_length=60)
    level = models.CharField(max_length=20, choices=LEVEL_CHOICES)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['position', 'pk']

    def __str__(self):
        return f"{self.name} ({self.level})"


def generate_share_key():
    return secrets.token_urlsafe(24)


class ShareLink(models.Model):
    """Secret-key link that shows a Hidden profile in full until it expires or is turned off."""
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="share_links")
    key = models.CharField(max_length=64, unique=True, default=generate_share_key, editable=False)
    expires_at = models.DateTimeField(null=True, blank=True, help_text="Empty means never expires")
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    label = models.CharField(max_length=80, blank=True)
    # Empty means every project; otherwise a visitor with this key sees only these.
    projects = models.ManyToManyField(Project, blank=True, related_name="share_links")
    # True once projects are picked: an emptied selection then shows none, never all.
    limited = models.BooleanField(default=False)
    open_count = models.PositiveIntegerField(default=0)
    first_opened_at = models.DateTimeField(null=True, blank=True)
    last_opened_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-pk']

    def is_expired(self, now):
        return self.expires_at is not None and self.expires_at <= now

    def is_usable(self, now):
        return self.active and not self.is_expired(now)

    def __str__(self):
        return f"Share link for {self.profile_id}"


class ShareLinkOpen(models.Model):
    """One visitor-day on one share link. Purged after 24 hours; totals live on the ShareLink."""
    link = models.ForeignKey(ShareLink, on_delete=models.CASCADE, related_name="opens")
    opened_at = models.DateTimeField(default=timezone.now)
    visitor_hash = models.CharField(max_length=64)
    day = models.DateField()

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=['link', 'visitor_hash', 'day'], name='unique_share_open_per_day')]
        indexes = [models.Index(fields=['opened_at'], name='sharelinkopen_opened_idx')]  # hourly purge


class ProfileView(models.Model):
    """One visitor-day. The hash is purged after 24 hours; counts live in DailyViewCount."""
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="view_hashes")
    day = models.DateField()
    visitor_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=['profile', 'day', 'visitor_hash'], name='unique_profile_view_per_day')]
        indexes = [models.Index(fields=['created_at'], name='profileview_created_idx')]  # hourly purge


class DailyViewCount(models.Model):
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="daily_views")
    day = models.DateField()
    count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-day']
        constraints = [models.UniqueConstraint(
            fields=['profile', 'day'], name='unique_daily_view_count')]


class Report(models.Model):
    REASON_CHOICES = [('spam', 'Spam'), ('impersonation', 'Impersonation'),
                      ('offensive', 'Offensive content'), ('other', 'Other')]
    DETAILS_MAX = 300
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="reports")
    reason = models.CharField(max_length=20, choices=REASON_CHOICES)
    details = models.CharField(max_length=DETAILS_MAX, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved = models.BooleanField(default=False)

    class Meta:
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return f"Report on {self.profile_id}: {self.reason}"


class UsernameRedirect(models.Model):
    """An old username that still redirects to the profile (and cannot be taken) until it expires."""
    old_username = models.CharField(max_length=30, unique=True)
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="old_usernames")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    def is_active(self, now):
        return self.expires_at > now

    def __str__(self):
        return f"{self.old_username} -> {self.profile_id}"


def preview_image_path(instance, filename):
    """Random file name under previews/: never anything taken from the remote site."""
    ext = filename.rsplit('.', 1)[-1] if '.' in filename else 'webp'
    return f'previews/{uuid.uuid4().hex}.{ext}'


class LinkPreview(models.Model):
    """Cached public metadata of a linked page, shared by everyone who links to that URL.

    Only what the page publishes about itself is stored (title, description, site name and a
    re-encoded thumbnail copied to our own storage). Never filled during a page view.
    """
    PENDING, OK, FAILED, BLOCKED = 'pending', 'ok', 'failed', 'blocked'
    STATUS_CHOICES = [(PENDING, 'Pending'), (OK, 'Ready'), (FAILED, 'Failed'), (BLOCKED, 'Blocked')]

    url_hash = models.CharField(max_length=64, unique=True)   # sha256 of the normalised URL
    url = models.URLField(max_length=2000)
    final_url = models.URLField(max_length=2000, blank=True)
    title = models.CharField(max_length=300, blank=True)
    description = models.CharField(max_length=500, blank=True)
    site_name = models.CharField(max_length=100, blank=True)
    image = models.ImageField(upload_to=preview_image_path, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING, db_index=True)
    fetched_at = models.DateTimeField(null=True, blank=True)
    next_refresh_at = models.DateTimeField(null=True, blank=True)   # null = due now
    fail_count = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(default=timezone.now)   # last time a profile referenced it

    class Meta:
        indexes = [models.Index(fields=['next_refresh_at'], name='linkpreview_due_idx')]

    def __str__(self):
        return f'{self.url} ({self.status})'


class StorageDeletion(models.Model):
    """A stored file that should be gone but could not be deleted yet."""
    name = models.CharField(max_length=500, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name
