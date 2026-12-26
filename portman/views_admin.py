"""Staff-only stats page, mounted at /admin/portman-stats/."""
from django.contrib import admin
from django.shortcuts import render

from .services import stats


def stats_view(request):
    rows = stats.daily_rows()
    context = {**admin.site.each_context(request), 'title': 'Portman stats (last 30 days)',
               'rows': rows, 'totals': stats.totals(rows)}
    return render(request, 'admin/portman_stats.html', context)
