"""Serve uploaded media from MEDIA_ROOT.

Used for local storage (and pictures that are part of the repository). With Supabase Storage
configured, pages link to the bucket directly and do not come through here.
"""
from django.conf import settings
from django.views.decorators.http import require_GET
from django.views.static import serve


@require_GET
def media(request, path):
    return serve(request, path, document_root=settings.MEDIA_ROOT)
