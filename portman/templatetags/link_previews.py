"""Template helpers for link-preview cards. Everything returned is plain text (autoescaped)."""
from urllib.parse import urlsplit

from django import template

from ..services.link_previews import normalize_url

register = template.Library()


@register.filter
def lookup(mapping, key):
    """mapping[key] or None (never raises)."""
    try:
        return mapping.get(key)
    except AttributeError:
        return None


@register.filter
def is_web_url(url):
    """True only for http(s) URLs: anything else is not rendered as a link."""
    return normalize_url(url) is not None


@register.filter
def hostname(url):
    try:
        return urlsplit(url or '').hostname or ''
    except ValueError:
        return ''
