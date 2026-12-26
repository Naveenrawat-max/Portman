"""Pre-blurred photo for Hidden cards, so the original detail is never sent to visitors."""
import base64
import io

from django.core.cache import cache
from PIL import Image, ImageFilter, ImageOps

TINY = 16      # downscale to 16x16: detail is gone before the blur
OUT = 160
CACHE_SECONDS = 3600


def _render(field_file):
    with field_file.open('rb') as fh:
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
    cache_key = f'blurred:{pic.name}'
    uri = cache.get(cache_key)
    if uri is None:
        try:
            uri = _render(pic)
        except Exception:
            return None
        cache.set(cache_key, uri, CACHE_SECONDS)
    return uri
