from django.shortcuts import render


def csrf_failure(request, reason=''):
    """Styled 403 for a failed CSRF check (expired form, blocked cookies)."""
    return render(request, '403_csrf.html', status=403)
