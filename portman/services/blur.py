"""Pre-blurred photo for Hidden cards, so the original detail is never sent to visitors."""
import base64
import hashlib
import io

from django.core.cache import cache
from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

from . import media

TINY = 16      # downscale to 16x16: detail is gone before the blur
OUT = 160
CACHE_SECONDS = 30 * 24 * 3600   # a new photo gets a new name, so a cached blur never goes stale
RETRY_SECONDS = 3600
UNREADABLE = (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError)


def _render(field_file):
    path = media.local_path(field_file)
    if path is None:
        raise OSError('photo is not available')
    with open(path, 'rb') as fh:
        img = Image.open(fh)
        img = ImageOps.exif_transpose(img).convert('RGB')
        img = ImageOps.fit(img, (TINY, TINY))
    img = img.resize((OUT, OUT), Image.BICUBIC).filter(ImageFilter.GaussianBlur(8))
    buf = io.BytesIO()
    img.save(buf, 'JPEG', quality=50)
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')


def blurred_data_uri(profile):
    """Data URI of a tiny blurred photo, or None (no photo or unreadable)."""
    pic = profile.profile_picture
    if not pic:
        return None
    cache_key = 'blurred:' + hashlib.sha256(pic.name.encode('utf-8')).hexdigest()
    uri = cache.get(cache_key)
    if uri is None:
        # Remembered before the download, so a slow storage service is tried by one request only.
        cache.set(cache_key, '', RETRY_SECONDS)
        try:
            uri = _render(pic)
        except UNREADABLE:
            uri = ''          # remember the failure so a broken file is not re-read every request
        cache.set(cache_key, uri, CACHE_SECONDS if uri else RETRY_SECONDS)
    return uri or None
