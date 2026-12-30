from django.conf import settings
from django.db.models import Case, CharField, OuterRef, Subquery, Value, When
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.serializers import BooleanField

from accounts.authentication import authenticated_user
from media.models import Movie, TVShow

from ..api_imports import ApiImportProvider
from ..choices import MediaType
from ..import_errors import WetrakrErrorCode
from ..models import WetrakrFailedSend
from ..serializers import WetrakrConnectionSerializer, WetrakrFailedSendSerializer
from ..tasks.wetrakr import wetrakr_provider
from ..wetrakr_api import TokenSet, build_authorize_url, exchange_code, new_pkce_pair, revoke_tokens
from ..wetrakr_sync import retry_send
from .api_imports import (
    ApiImportError,
    ApiImportView,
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
    def patch(self, request):
        if 'two_way_sync' not in request.data:
            return super().patch(request)
        connection = self.connection_or_error(request)
        connection.two_way_sync = BooleanField().run_validation(request.data['two_way_sync'])
        connection.save(update_fields=['two_way_sync', 'updated_at'])
        if not connection.two_way_sync:
            connection.failed_sends.all().delete()
        return Response(self.connection_serializer(connection).data)


def _failed_sends(user):
    movie = Movie.objects.filter(tmdb_id=OuterRef('tmdb_id')).values('title')[:1]
    show = TVShow.objects.filter(tmdb_id=OuterRef('tmdb_id')).values('name')[:1]
    title = Case(When(media_type=MediaType.MOVIE, then=Subquery(movie)), default=Subquery(show))
    return WetrakrFailedSend.objects.filter(connection__user=user).annotate(
        title=Coalesce(title, Value(''), output_field=CharField())
    )


class WetrakrFailedSendListView(generics.ListAPIView):
    serializer_class = WetrakrFailedSendSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        return _failed_sends(self.request.user).order_by('-created_at', '-id')


class WetrakrFailedSendDeleteView(generics.DestroyAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return WetrakrFailedSend.objects.filter(connection__user=authenticated_user(self.request))


class WetrakrFailedSendRetryView(_Wetrakr, ApiImportView):
    def post(self, request, pk: int):
        entry = get_object_or_404(_failed_sends(request.user).select_related('connection'), pk=pk)
        if entry.connection.needs_reconnect:
            raise ApiImportError(
                status.HTTP_409_CONFLICT, self.not_connected_code, _('Reconnect WeTrakr before trying again.')
            )
        if retry_send(entry):
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(WetrakrFailedSendSerializer(entry).data)


class WetrakrConnectionView(_Wetrakr, ConnectionView):
    def revoke(self, connection) -> None:
        revoke_tokens(connection.access_token, connection.refresh_token)
