from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError

from portman.models import StorageDeletion


class Command(BaseCommand):
    help = 'Delete stored files whose deletion failed earlier.'

    def handle(self, *args, **options):
        remove = getattr(default_storage, 'remove', default_storage.delete)
        done = 0
        for row in StorageDeletion.objects.order_by('pk')[:50]:
            try:
                remove(row.name)
            except Exception as exc:   # storage is probably still down: try again next time
                raise CommandError(f'Could not delete a stored file: {type(exc).__name__}') from exc
            row.delete()
            done += 1
        self.stdout.write(f'Deleted {done} leftover files.')
