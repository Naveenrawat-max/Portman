"""Uploaded media in Supabase Storage, through its S3-compatible API.

Visitors load pictures straight from the public bucket URL, so no picture passes through the
web service. File names are random and never reused, which is why they can be cached.
"""
import logging

from django.shortcuts import redirect
from django.contrib import messages
from storages.backends.s3 import S3Storage

logger = logging.getLogger(__name__)


class StorageError(Exception):
    """A file could not be written to storage."""


class SupabaseStorage(S3Storage):
    def _save(self, name, content):
        try:
            return super()._save(name, content)
        except Exception as exc:
            logger.warning('Upload to storage failed', exc_info=True)
            raise StorageError('upload failed') from exc

    def delete(self, name):
        # Runs after the database commit: a storage outage must not turn that into an error page.
        try:
            super().delete(name)
        except Exception:
            logger.warning('Could not delete a file from storage', exc_info=True)


class StorageErrorMiddleware:
    """Show a message instead of an error page when an upload cannot be stored."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if not isinstance(exception, StorageError):
            return None
        messages.error(request, 'The picture could not be saved. Try again in a few minutes.')
        return redirect('dashboard')
