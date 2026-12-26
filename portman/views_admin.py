"""Staff-only stats page, mounted at /admin/portman-stats/."""
from django.contrib import admin
from django.shortcuts import render

from .services import ratelimit, stats

ADMIN_LOGIN_NAME_LIMIT = 10
ADMIN_LOGIN_NAME_WINDOW = 900


def stats_view(request):
    rows = stats.daily_rows()
    context = {**admin.site.each_context(request), 'title': 'Portman stats (last 30 days)',
               'rows': rows, 'totals': stats.totals(rows)}
    return render(request, 'admin/portman_stats.html', context)


def admin_login(request, extra_context=None):
    """Django's admin login behind a per-IP and per-username throttle (POSTs only)."""
    if request.method == 'POST':
        from .views_accounts import too_many_requests
        ip_ok = ratelimit.hit(request, 'admin-login')
        name_ok = ratelimit.hit_identifier(
            'admin-login', request.POST.get('username', ''),
            ADMIN_LOGIN_NAME_LIMIT, ADMIN_LOGIN_NAME_WINDOW)
        if not (ip_ok and name_ok):
            return too_many_requests(request)
    return admin.site.login(request, extra_context)
