import re

from django import template
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

register = template.Library()
SEPARATORS = ('/', '-', '@', '.', '_', '?', '&', '=', ' ')


@register.filter
def shorturl(value):
    """A link as people read it: no scheme, no "www.", no trailing slash."""
    return re.sub(r'^https?://(www\.)?', '', str(value), flags=re.I).rstrip('/')


def _lines(text, width):
    """Cut after the last separator that fits, so words and names stay whole where they can."""
    while len(text) > width:
        cut = max(text.rfind(mark, 0, width) for mark in SEPARATORS) + 1
        if cut < width // 3:   # no useful break point: cut mid-word
            cut = width
        yield text[:cut]
        text = text[cut:]
    yield text


@register.filter
def softwrap(value, width):
    """Break `value` into lines of at most `width` characters, joined with <br/>.

    xhtml2pdf cannot break a long URL, so in narrow columns it would run into the next one.
    Every chunk is escaped before the markup is added. An empty or invalid width leaves
    the text unchanged (still escaped by normal autoescaping).
    """
    try:
        width = int(width)
    except (TypeError, ValueError):
        return value
    text = str(value)
    if width < 4 or len(text) <= width:
        return value
    return mark_safe('<br/>'.join(conditional_escape(c) for c in _lines(text, width)))
