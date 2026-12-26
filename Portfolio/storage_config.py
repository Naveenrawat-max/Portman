"""Turn the SUPABASE_* settings into a Django STORAGES entry."""
from urllib.parse import urlsplit

from botocore.config import Config
from django.core.exceptions import ImproperlyConfigured

# Names are random and never reused. A week keeps repeat visits free of egress while a deleted
# picture still drops out of caches.
CACHE_CONTROL = 'public, max-age=604800'


def supabase_storage(values):
    missing = [name for name, value in values.items() if not value]
    if missing:
        # Half a configuration would silently write uploads to a disk that is wiped on restart.
        raise ImproperlyConfigured(f'Supabase Storage needs: {", ".join(missing)}')
    endpoint = values['SUPABASE_S3_ENDPOINT'].rstrip('/')
    parts = urlsplit(endpoint)
    if parts.scheme != 'https' or not parts.netloc:
        raise ImproperlyConfigured('SUPABASE_S3_ENDPOINT must be an https:// address.')
    host = parts.netloc.replace('.storage.supabase.', '.supabase.')
    bucket = values['SUPABASE_BUCKET']
    return {
        'BACKEND': 'portman.storage.SupabaseStorage',
        'OPTIONS': {
            'endpoint_url': endpoint,
            'region_name': values['SUPABASE_S3_REGION'],
            'access_key': values['SUPABASE_S3_ACCESS_KEY_ID'],
            'secret_key': values['SUPABASE_S3_SECRET_ACCESS_KEY'],
            'bucket_name': bucket,
            'custom_domain': f'{host}/storage/v1/object/public/{bucket}',
            'querystring_auth': False,
            'file_overwrite': False,
            'default_acl': None,
            'object_parameters': {'CacheControl': CACHE_CONTROL},
            'client_config': Config(
                signature_version='s3v4', s3={'addressing_style': 'path'},
                # Newer AWS defaults add checksum trailers that S3-compatible services reject.
                request_checksum_calculation='when_required', response_checksum_validation='when_required',
                # Short, so a stalled storage service cannot hold a request for minutes.
                connect_timeout=3, read_timeout=8, retries={'total_max_attempts': 2}),
        },
    }
