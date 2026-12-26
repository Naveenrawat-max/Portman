"""Plain validators shared by models and forms."""
import re

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

USERNAME_RE = re.compile(r'^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$')
USERNAME_MIN, USERNAME_MAX = 3, 30

RESERVED_USERNAMES = frozenset({
    'admin', 'login', 'logout', 'register', 'api', 'settings', 'dashboard',
    'static', 'media', 'user', 'users', 'about', 'privacy', 'terms', 'help',
    'support', 'portman', 'www', 'report', 'verify', 'password', 'robots',
    'sitemap', 'favicon', 'reset', 'password-reset', 'healthz', 'tasks',
})


def validate_username(value):
    """3-30 chars of lowercase a-z, 0-9 and hyphen; no edge hyphens; not reserved."""
    if not (USERNAME_MIN <= len(value) <= USERNAME_MAX):
        raise ValidationError(
            f'Username must be {USERNAME_MIN}-{USERNAME_MAX} characters.', code='username_length')
    if not USERNAME_RE.match(value):
        raise ValidationError(
            'Use only lowercase letters, numbers and hyphens (no hyphen at the start or end).',
            code='username_chars')
    if value in RESERVED_USERNAMES:
        raise ValidationError('This username is reserved.', code='username_reserved')


# --- Profile builder rules ---------------------------------------------------
HEADLINE_MAX, BIO_MAX = 120, 1000
YEARS_MIN, YEARS_MAX = 0, 60
TEXT_MAX = 3000          # description and tools_used fields
MAX_ITEMS = {            # entries per dashboard section (custom links have their own cap below)
    'project': 30, 'work_experience': 30, 'education': 20, 'skill': 50, 'technology': 50,
    'certification': 50, 'publication': 50, 'achievement': 50, 'language': 20,
}
MAX_FEATURED_PROJECTS = 3
MAX_PROJECT_IMAGES = 6
MAX_CUSTOM_LINKS = 5
ALLOWED_URL_SCHEMES = ('http', 'https')
YEAR_MIN, YEAR_MAX = 1950, 2100
_http_url = URLValidator(schemes=ALLOWED_URL_SCHEMES)


def validate_http_url(value):
    """Only http and https links (no ftp, javascript, data ...)."""
    _http_url(value)


def validate_year(value):
    if value is not None and not (YEAR_MIN <= value <= YEAR_MAX):
        raise ValidationError(f'Enter a year between {YEAR_MIN} and {YEAR_MAX}.', code='year_range')


def validate_date_range(start, end):
    """End must not be before start; an empty end means ongoing. Works for dates and years."""
    if start is not None and end is not None and end < start:
        raise ValidationError('The end must not be before the start.', code='date_order')


def validate_headline(value):
    if len(value or '') > HEADLINE_MAX:
        raise ValidationError(f'Headline can be at most {HEADLINE_MAX} characters.', code='headline_length')


def validate_bio(value):
    if len(value or '') > BIO_MAX:
        raise ValidationError(f'Bio can be at most {BIO_MAX} characters.', code='bio_length')


def validate_long_text(value):
    """Cap on free-text fields such as descriptions: keeps pages and PDF exports small."""
    if len(value or '') > TEXT_MAX:
        raise ValidationError(f'Text can be at most {TEXT_MAX} characters.', code='text_length')


def validate_item_count(existing, limit, label):
    _check_room(existing, limit, f'You can add at most {limit} {label}.', 'item_limit')


def validate_years_experience(value):
    if value is not None and not (YEARS_MIN <= value <= YEARS_MAX):
        raise ValidationError(
            f'Years of experience must be between {YEARS_MIN} and {YEARS_MAX}.', code='years_range')


def validate_salary(value):
    """Salary is optional; when given it cannot be negative."""
    if value is not None and value < 0:
        raise ValidationError('Salary cannot be negative.', code='salary_negative')


def _check_room(existing_count, limit, message, code):
    if existing_count >= limit:
        raise ValidationError(message, code=code)


def validate_featured_count(existing_other_featured):
    """Pass how many OTHER projects are already featured."""
    _check_room(existing_other_featured, MAX_FEATURED_PROJECTS,
                f'You can feature at most {MAX_FEATURED_PROJECTS} projects.', 'featured_limit')


def validate_image_count(existing_images):
    _check_room(existing_images, MAX_PROJECT_IMAGES,
                f'A project can have at most {MAX_PROJECT_IMAGES} images.', 'image_limit')


def validate_link_count(existing_links):
    _check_room(existing_links, MAX_CUSTOM_LINKS,
                f'You can add at most {MAX_CUSTOM_LINKS} custom links.', 'link_limit')
