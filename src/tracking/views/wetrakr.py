from django.conf import settings
from django.utils.translation import gettext as _

from ..api_imports import ApiImportProvider
from ..import_errors import WetrakrErrorCode
from ..serializers import WetrakrConnectionSerializer
from ..tasks.wetrakr import wetrakr_provider
from ..wetrakr_api import TokenSet, build_authorize_url, exchange_code, new_pkce_pair, revoke_tokens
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


class _Wetrakr:
    provider: ApiImportProvider = wetrakr_provider
    connection_serializer: type = WetrakrConnectionSerializer
    session_key = 'wetrakr_oauth'
    not_configured_code = WetrakrErrorCode.WETRAKR_NOT_CONFIGURED
    not_connected_code = WetrakrErrorCode.WETRAKR_NOT_CONNECTED
    busy_code = WetrakrErrorCode.WETRAKR_SYNC_BUSY

    def not_configured_message(self) -> str:
        return _('WeTrakr API imports are not configured on this server.')

    def busy_message(self) -> str:
        return _('A WeTrakr import is already running.')


def _token_fields(tokens: TokenSet) -> dict:
    return {
        'access_token': tokens.access_token,
        'refresh_token': tokens.refresh_token,
        'access_expires_at': tokens.access_expires_at,
        'refresh_expires_at': tokens.refresh_expires_at,
    }


class WetrakrStatusView(_Wetrakr, StatusView):
    pass


class WetrakrAuthorizeView(_Wetrakr, AuthorizeView):
    def authorization(self, request, state: str) -> tuple[str, dict]:
        verifier, challenge = new_pkce_pair()
        uri = redirect_uri(request, getattr(settings, 'WETRAKR_REDIRECT_URI', ''), 'wetrakr_callback')
        return build_authorize_url(uri, state, challenge), {'verifier': verifier}


class WetrakrCallbackView(_Wetrakr, CallbackView):
    result_param = 'wetrakr'

    def connection_fields(self, request, pending: dict) -> dict:
        return _token_fields(exchange_code(request.query_params['code'], pending['verifier']))


class WetrakrConfirmView(_Wetrakr, ConfirmView):
    pass


class WetrakrSyncView(_Wetrakr, SyncView):
    pass


class WetrakrSettingsView(_Wetrakr, SettingsView):
    pass


class WetrakrConnectionView(_Wetrakr, ConnectionView):
    def revoke(self, connection) -> None:
        revoke_tokens(connection.access_token, connection.refresh_token)
