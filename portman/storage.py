"""Uploaded media in Supabase Storage, through its S3-compatible API.

Visitors load pictures straight from the public bucket URL, so no picture passes through the
web service. File names are random and never reused, which is why they can be cached.
"""
import logging
import time

from django.contrib import messages
from django.core.exceptions import SuspiciousOperation
from django.shortcuts import redirect
from storages.backends.s3 import S3Storage

logger = logging.getLogger(__name__)

DELETE_PAUSE = 60


class StorageError(Exception):
    """A file could not be written to storage."""


class SupabaseStorage(S3Storage):
    _failed_at = None   # last failed delete, to stop trying one file after another in an outage

    def save(self, name, content, max_length=None):
        # The whole save: Django first asks the service whether the name is free.
        try:
            return super().save(name, content, max_length)
        except SuspiciousOperation:
            raise
        except Exception as exc:
            logger.warning('Upload to storage failed', exc_info=True)
            raise StorageError('upload failed') from exc

    def delete(self, name):
        # Runs after the database commit: a storage outage must not turn that into an error page.
        if self._failed_at is None or time.monotonic() - self._failed_at > DELETE_PAUSE:
            try:
                self.remove(name)
                return
            except Exception:
                self._failed_at = time.monotonic()
                logger.warning('Could not delete %s from storage; will retry', name, exc_info=True)
        # The file is still public, so write it down for `retry_deletions`.
        from .models import StorageDeletion
        StorageDeletion.objects.get_or_create(name=name)

    def remove(self, name):
        """Delete now, raising if the service refuses."""
        super().delete(name)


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
