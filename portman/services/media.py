"""Local copies of uploaded files, for code that needs a file on disk (PDF export, photo blur).

With remote storage each file is downloaded once and kept until the service restarts. Names are
random and never reused, so a copy cannot go stale, and Supabase egress is paid only once.
"""
import logging
import os
import tempfile

from django.conf import settings
from django.core.files.storage import FileSystemStorage

logger = logging.getLogger(__name__)

MAX_CACHED_BYTES = 8 * 1024 * 1024
CACHE_URL = '/media-cache/'   # only understood by pdf.link_callback; not a web address


def is_local(field_file):
    return isinstance(field_file.storage, FileSystemStorage)


def local_path(field_file):
    """Path of the file on disk, or None if it is missing or cannot be fetched."""
    name = field_file.name
    if not name:
        return None
    if is_local(field_file):
        path = field_file.path
        return path if os.path.isfile(path) else None
    root = os.path.realpath(settings.MEDIA_CACHE_ROOT)
    path = os.path.realpath(os.path.join(root, name))
    if os.path.commonpath([root, path]) != root:
        return None
    if os.path.isfile(path):
        return path
    try:
        with field_file.storage.open(name, 'rb') as fh:
            data = fh.read(MAX_CACHED_BYTES + 1)
        if len(data) > MAX_CACHED_BYTES:
            return None
        os.makedirs(os.path.dirname(path), exist_ok=True)
        handle, partial = tempfile.mkstemp(dir=os.path.dirname(path))
        with os.fdopen(handle, 'wb') as out:
            out.write(data)
        os.replace(partial, path)
    except Exception:   # network and storage-client errors are not all OSError
        logger.warning('Could not fetch a file from storage', exc_info=True)
        return None
    return path
