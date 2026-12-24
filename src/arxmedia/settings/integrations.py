"""Third-party integration settings."""

import os

from .base import BASE_DIR

TMDB_API_KEY = os.environ.get('TMDB_API_KEY', '')
TMDB_BASE_URL = 'https://api.themoviedb.org/3'
TVMAZE_BASE_URL = 'https://api.tvmaze.com'
TMDB_IMAGE_BASE_URL = 'https://image.tmdb.org/t/p'
# Seconds an identical episode-credits sync stays deduplicated after being queued.
TMDB_CREDITS_SYNC_LOCK_TTL = 10 * 60

RADARR_URL = os.environ.get('RADARR_URL', '').strip().rstrip('/')
RADARR_API_KEY = os.environ.get('RADARR_API_KEY', '').strip()
RADARR_PUBLIC_URL = os.environ.get('RADARR_PUBLIC_URL', '').strip().rstrip('/') or RADARR_URL
RADARR_VERIFY_SSL = os.environ.get('RADARR_VERIFY_SSL', 'True').strip().lower() not in ('false', '0', 'no')

SONARR_URL = os.environ.get('SONARR_URL', '').strip().rstrip('/')
SONARR_API_KEY = os.environ.get('SONARR_API_KEY', '').strip()
SONARR_PUBLIC_URL = os.environ.get('SONARR_PUBLIC_URL', '').strip().rstrip('/') or SONARR_URL
SONARR_VERIFY_SSL = os.environ.get('SONARR_VERIFY_SSL', 'True').strip().lower() not in ('false', '0', 'no')

JELLYFIN_URL = os.environ.get('JELLYFIN_URL', '').strip().rstrip('/')
JELLYFIN_API_KEY = os.environ.get('JELLYFIN_API_KEY', '').strip()
JELLYFIN_PUBLIC_URL = os.environ.get('JELLYFIN_PUBLIC_URL', '').strip().rstrip('/') or JELLYFIN_URL
JELLYFIN_VERIFY_SSL = os.environ.get('JELLYFIN_VERIFY_SSL', 'True').strip().lower() not in ('false', '0', 'no')

WETRAKR_CLIENT_ID = os.environ.get('WETRAKR_CLIENT_ID', '').strip()
WETRAKR_CLIENT_SECRET = os.environ.get('WETRAKR_CLIENT_SECRET', '').strip()
WETRAKR_API_URL = 'https://api.wetrakr.com'
WETRAKR_REDIRECT_URI = os.environ.get('WETRAKR_REDIRECT_URI', '').strip()
WETRAKR_API_TIMEOUT = 30.0

ANILIST_CLIENT_ID = os.environ.get('ANILIST_CLIENT_ID', '').strip()
ANILIST_CLIENT_SECRET = os.environ.get('ANILIST_CLIENT_SECRET', '').strip()
ANILIST_REDIRECT_URI = os.environ.get('ANILIST_REDIRECT_URI', '').strip()
ANILIST_SHOW_ADULT = os.environ.get('ANILIST_SHOW_ADULT', 'False').strip().lower() in ('true', '1', 'yes')
ANILIST_API_URL = 'https://graphql.anilist.co'
ANILIST_AUTH_URL = 'https://anilist.co/api/v2/oauth'
ANILIST_API_TIMEOUT = 30.0

DJANGO_VITE = {
    'default': {
        'dev_mode': os.environ.get('DJANGO_VITE_DEV_MODE', 'False') == 'True',
        'dev_server_protocol': os.environ.get('DJANGO_VITE_DEV_SERVER_PROTOCOL', 'http'),
        'dev_server_host': os.environ.get('DJANGO_VITE_DEV_SERVER_HOST', 'localhost'),
        'dev_server_port': int(os.environ.get('DJANGO_VITE_DEV_SERVER_PORT', '5173')),
        'manifest_path': BASE_DIR / 'web' / 'static' / 'web' / '.vite' / 'manifest.json',
        'static_url_prefix': 'web',
    }
}
