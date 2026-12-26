"""Safe image uploads: verify with Pillow, re-encode (drops EXIF/GPS), random filename."""
import io
import uuid

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 5 * 1024 * 1024
MAX_DIMENSION = 2400
MAX_PIXELS = 25_000_000   # decode budget: bigger images are rejected before pixels are loaded
# Pillow format -> (extension, save kwargs)
FORMATS = {
    'JPEG': ('jpg', {'quality': 85, 'optimize': True}),
    'PNG': ('png', {'optimize': True}),
    'WEBP': ('webp', {'quality': 85}),
}
# Only these decoders ever run: Pillow would otherwise try every format it knows (EPS, TIFF ...).
ALLOWED_FORMATS = tuple(FORMATS)
INVALID = 'Upload a valid JPG, PNG or WebP image (max 5 MB).'


def _read(upload):
    if upload.size > MAX_BYTES:
        raise ValidationError('Image is too large (max 5 MB).', code='image_size')
    upload.seek(0)
    return upload.read(MAX_BYTES + 1)


def _open_verified(data):
    """Return (format, decoded image) or raise ValidationError."""
    try:
        probe = Image.open(io.BytesIO(data), formats=ALLOWED_FORMATS)
        fmt = probe.format
        if probe.width * probe.height > MAX_PIXELS:
            raise ValidationError('Image dimensions are too large.', code='image_pixels')
        probe.verify()
        img = Image.open(io.BytesIO(data), formats=ALLOWED_FORMATS)
        if img.width * img.height > MAX_PIXELS:
            raise ValidationError('Image dimensions are too large.', code='image_pixels')
        img.load()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValidationError(INVALID, code='image_invalid')
    if fmt not in FORMATS:
        raise ValidationError(INVALID, code='image_format')
    return fmt, img


def _clean_copy(img, fmt):
    """Apply EXIF orientation, bound the size, and copy pixels only (no metadata)."""
    img = ImageOps.exif_transpose(img)
    img.thumbnail((MAX_DIMENSION, MAX_DIMENSION))
    if fmt == 'JPEG' and img.mode != 'RGB':
        img = img.convert('RGB')
    elif img.mode not in ('RGB', 'RGBA', 'L', 'LA'):
        img = img.convert('RGBA')
    clean = Image.new(img.mode, img.size)
    clean.paste(img)
    return clean


def process_image(upload):
    """Validate an UploadedFile and return a re-encoded ContentFile with a random name."""
    fmt, img = _open_verified(_read(upload))
    ext, kwargs = FORMATS[fmt]
    out = io.BytesIO()
    _clean_copy(img, fmt).save(out, fmt, **kwargs)
    return ContentFile(out.getvalue(), name=f'{uuid.uuid4().hex}.{ext}')
