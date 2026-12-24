from django.conf import settings
from django.utils.translation import gettext as _

from ..anilist_api import build_authorize_url, exchange_code, fetch_viewer
from ..api_imports import ApiImportProvider
from ..import_errors import AniListErrorCode
from ..serializers import AniListConnectionSerializer
from ..tasks.anilist import anilist_provider
from .api_imports import (
    AuthorizeView,
    CallbackView,
    ConfirmView,
    ConnectionView,
    SettingsView,
    StatusView,
    SyncView,
    redirect_uri,
)


class _AniList:
    provider: ApiImportProvider = anilist_provider
    connection_serializer: type = AniListConnectionSerializer
    session_key = 'anilist_oauth'
    not_configured_code = AniListErrorCode.ANILIST_NOT_CONFIGURED
    not_connected_code = AniListErrorCode.ANILIST_NOT_CONNECTED
    busy_code = AniListErrorCode.ANILIST_SYNC_BUSY

    def not_configured_message(self) -> str:
        return _('AniList imports are not configured on this server.')

    def busy_message(self) -> str:
        return _('An AniList import is already running.')


def _redirect_uri(request) -> str:
    return redirect_uri(request, getattr(settings, 'ANILIST_REDIRECT_URI', ''), 'anilist_callback')


class AniListStatusView(_AniList, StatusView):
    pass


class AniListAuthorizeView(_AniList, AuthorizeView):
    def authorization(self, request, state: str) -> tuple[str, dict]:
        return build_authorize_url(_redirect_uri(request), state), {}


class AniListCallbackView(_AniList, CallbackView):
    result_param = 'anilist'

    def connection_fields(self, request, pending: dict) -> dict:
        tokens = exchange_code(request.query_params['code'], _redirect_uri(request))
        viewer = fetch_viewer(tokens.access_token)
        return {
            'access_token': tokens.access_token,
            'refresh_token': tokens.refresh_token,
            'access_expires_at': tokens.access_expires_at,
            'anilist_user_id': viewer['id'],
            'anilist_username': viewer['name'][:100],
        }


class AniListConfirmView(_AniList, ConfirmView):
    pass


class AniListSyncView(_AniList, SyncView):
    pass


class AniListSettingsView(_AniList, SettingsView):
    pass


class AniListConnectionView(_AniList, ConnectionView):
    pass
