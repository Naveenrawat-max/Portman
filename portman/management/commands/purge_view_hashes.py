from django.core.management.base import BaseCommand

from portman.services import views_counter


class Command(BaseCommand):
    help = 'Delete visitor hashes older than 24 hours (daily totals are kept).'

    def handle(self, *args, **options):
        deleted = views_counter.purge_old_hashes()
        self.stdout.write(f'Purged {deleted} visitor hashes.')
