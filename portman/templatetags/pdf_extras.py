from django import template
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

register = template.Library()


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
    chunks = [text[i:i + width] for i in range(0, len(text), width)]
    return mark_safe('<br/>'.join(conditional_escape(c) for c in chunks))
