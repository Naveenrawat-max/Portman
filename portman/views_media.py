"""Serve uploaded media from MEDIA_ROOT.

Fine for a single-instance deploy with a persistent disk; move to object
storage (see README, known v2 list) before scaling out.
"""
from django.conf import settings
from django.views.decorators.http import require_GET
from django.views.static import serve


@require_GET
def media(request, path):
    return serve(request, path, document_root=settings.MEDIA_ROOT)
