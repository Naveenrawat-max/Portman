"""Daily sign-up, verification and publish counts for the admin stats page."""
import datetime

from django.contrib.auth.models import User
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone

from portman.models import Profile

DAYS = 30


def _per_day(queryset, field, start):
    rows = (queryset.filter(**{f'{field}__gte': start}).annotate(d=TruncDate(field))
            .values('d').annotate(n=Count('pk')))
    return {r['d']: r['n'] for r in rows}


def daily_rows(today=None):
    today = today or timezone.localdate()
    first = today - datetime.timedelta(days=DAYS - 1)
    start = timezone.make_aware(datetime.datetime.combine(first, datetime.time.min))
    signups = _per_day(User.objects.all(), 'date_joined', start)
    verified = _per_day(Profile.objects.all(), 'verified_at', start)
    published = _per_day(Profile.objects.all(), 'first_published_at', start)
    rows = []
    for i in range(DAYS):
        day = first + datetime.timedelta(days=i)
        rows.append({'day': day, 'signups': signups.get(day, 0),
                     'verified': verified.get(day, 0), 'published': published.get(day, 0)})
    return rows


def totals(rows):
    return {k: sum(r[k] for r in rows) for k in ('signups', 'verified', 'published')}
