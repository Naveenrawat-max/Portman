"""Copy pictures that are still only in the media/ folder to the configured storage.

Run in the build command after switching to Supabase Storage. It only touches files that the
database refers to and that exist on disk, skips the ones already uploaded, and keeps their
names, so no database row changes. Large profile photos are scaled down first.
"""
import io
import os

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, default_storage
from django.core.management.base import BaseCommand, CommandError
from PIL import Image

from portman.models import LinkPreview, Profile, ProjectImage
from portman.services import images

# (model, field, longest side in pixels)
FIELDS = ((Profile, 'profile_picture', images.PROFILE_DIMENSION),
          (ProjectImage, 'image', images.PROJECT_DIMENSION),
          (LinkPreview, 'image', None))


def _shrunk(data, limit):
    """The picture re-encoded in its own format with metadata removed, or the original bytes."""
    try:
        fmt, img = images._open_verified(data)
    except images.ValidationError:
        return data
    out = io.BytesIO()
    images._clean_copy(img, fmt, limit).save(out, fmt, **images.FORMATS[fmt][1])
    return out.getvalue()


class Command(BaseCommand):
    help = 'Upload pictures from media/ that the database refers to and storage does not have yet.'

    def handle(self, *args, **options):
        if isinstance(default_storage, FileSystemStorage):
            self.stdout.write('Storage is the local media/ folder; nothing to copy.')
            return
        root = os.path.realpath(settings.MEDIA_ROOT)
        copied = skipped = failed = 0
        for model, field, limit in FIELDS:
            names = model.objects.exclude(**{field: ''}).exclude(**{f'{field}__isnull': True}) \
                .values_list(field, flat=True)
            for name in names.iterator():
                path = os.path.realpath(os.path.join(root, name))
                if os.path.commonpath([root, path]) != root or not os.path.isfile(path):
                    continue
                try:
                    if default_storage.exists(name):
                        skipped += 1
                        continue
                    with open(path, 'rb') as fh:
                        data = fh.read()
                    default_storage.save(name, ContentFile(_shrunk(data, limit) if limit else data))
                    copied += 1
                except Exception as exc:   # report and carry on: a build must not fail for one picture
                    failed += 1
                    self.stderr.write(f'Could not copy {name}: {type(exc).__name__}')
        self.stdout.write(f'Copied {copied} pictures to storage, {failed} failed.')
        if failed and not (copied or skipped):
            # Nothing works, so the settings are probably wrong: stop the build before it goes live.
            raise CommandError('Storage could not be reached. Check the SUPABASE_* settings.')
