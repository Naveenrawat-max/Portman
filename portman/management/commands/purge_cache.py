"""Delete expired rows from the database cache table.

Django's DatabaseCache removes an expired row only when that exact key is read again (or when
the table passes MAX_ENTRIES), so rate-limit rows would otherwise outlive their window.
Run daily, like `clearsessions`.
"""
from django.core.cache import DEFAULT_CACHE_ALIAS, caches
from django.core.cache.backends.db import DatabaseCache
from django.core.management.base import BaseCommand
from django.db import connections, router
from django.utils import timezone


class Command(BaseCommand):
    help = 'Delete expired rows from the database cache table.'

    def handle(self, *args, **options):
        backend = caches[DEFAULT_CACHE_ALIAS]
        if not isinstance(backend, DatabaseCache):
            self.stdout.write('The default cache is not a database cache; nothing to purge.')
            return
        connection = connections[router.db_for_write(backend.cache_model_class)]
        table = connection.ops.quote_name(backend._table)
        expires = connection.ops.quote_name('expires')
        now = connection.ops.adapt_datetimefield_value(timezone.now().replace(microsecond=0))
        with connection.cursor() as cursor:
            cursor.execute(f'DELETE FROM {table} WHERE {expires} < %s', [now])
            deleted = cursor.rowcount
        self.stdout.write(f'Purged {deleted} expired cache rows.')
