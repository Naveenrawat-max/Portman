"""Fetch link previews that are pending or stale, then drop rows nobody links to any more.

The web process already does this hourly, so no schedule is needed. Run it by hand only, on the web
service itself: preview images are files on its disk, so never schedule it as a separate Render cron job. Pending rows go first, then rows older than 14 days; rows that failed are
retried after 1 h, 6 h, 24 h and then every 7 days. `--limit` caps the work of one run.
"""
from django.core.management.base import BaseCommand

from portman.services import link_previews


class Command(BaseCommand):
    help = 'Refresh pending and stale link previews and purge unused ones.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=100, help='Maximum URLs to fetch in this run.')
        parser.add_argument('--no-purge', action='store_true',
                            help='Skip deleting previews that no profile has used for 30 days.')

    def handle(self, *args, **options):
        done = 0
        for row in link_previews.due_rows(max(options['limit'], 0)):
            try:
                link_previews.refresh_row(row)
                done += 1
            except Exception as exc:   # one bad row must not stop the run
                self.stderr.write(f'Skipped a preview: {type(exc).__name__}')
        self.stdout.write(f'Refreshed {done} link previews.')
        if not options['no_purge']:
            self.stdout.write(f'Purged {link_previews.purge_unused()} unused link previews.')
