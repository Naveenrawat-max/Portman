"""Resume PDF export page (owner only). HTTP handling only; rendering lives in services/pdf.py."""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .services.profiles import get_user_profile
from .forms_export import SIZE_CHOICES, TEMPLATE_CHOICES, ExportForm
from .sections import SECTIONS
from .services import pdf, ratelimit

LIMIT = 10
WINDOW = 3600


def _page(request, profile, status=200, error=''):
    groups = [(s, list(s.items(profile))) for s in SECTIONS]
    return render(request, 'dashboard/export_pdf.html', {
        'profile': profile, 'groups': groups, 'templates': TEMPLATE_CHOICES, 'sizes': SIZE_CHOICES,
        'has_bio': bool(profile.bio), 'error': error}, status=status)


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def export_pdf(request):
    profile = get_user_profile(request.user)
    if request.method == 'GET':
        return _page(request, profile)
    form = ExportForm(request.POST)
    if not form.is_valid():
        return HttpResponseBadRequest('Invalid export options')
    if not ratelimit.hit_user(request.user.pk, 'pdf_export', LIMIT, WINDOW):
        return _page(request, profile, 429, 'Too many exports. Try again in an hour.')
    try:
        data = pdf.build_resume_pdf(profile, form.options(request.POST))
    except pdf.PdfTooLarge as exc:
        return _page(request, profile, 400, str(exc))
    except pdf.PdfError:
        return _page(request, profile, 500, 'Could not build the PDF. Please try again.')
    response = HttpResponse(data, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{profile.username}-resume.pdf"'
    response['Cache-Control'] = 'private, no-store'
    return response
