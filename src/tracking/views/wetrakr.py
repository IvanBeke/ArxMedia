import secrets
from functools import partial
from urllib.parse import urlencode

from django.conf import settings
from django.db import transaction
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.translation import gettext as _
from rest_framework import permissions, status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from accounts.authentication import authenticated_user

from ..choices import ApiImportFrequency, DataTransferSource
from ..fields import encrypt_text
from ..import_errors import WetrakrErrorCode
from ..models import DataTransferJob, RecurrentImport, WetrakrConnection
from ..serializers import (
    DataTransferJobSerializer,
    WetrakrConfirmSerializer,
    WetrakrConnectionSerializer,
    WetrakrSettingsSerializer,
    WetrakrSyncSerializer,
)
from ..tasks import run_manual_import, run_one_time_import, run_scheduled_import
from ..tasks.wetrakr import create_job
from ..wetrakr_api import (
    TokenSet,
    WetrakrError,
    build_authorize_url,
    exchange_code,
    is_configured,
    new_pkce_pair,
    revoke_tokens,
)
from ..wetrakr_sync import compute_next_run, has_active_job, wetrakr_schedules

SESSION_KEY = 'wetrakr_oauth'
RESULT_PATH = '/data'


class WetrakrApiError(APIException):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(detail={'error_code': code, 'detail': message}, code=code)
        self.status_code = status_code


def _require_configured() -> None:
    if not is_configured():
        raise WetrakrApiError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            WetrakrErrorCode.WETRAKR_NOT_CONFIGURED,
            _('WeTrakr API imports are not configured on this server.'),
        )


def _connection_or_error(request, pending: bool | None = False) -> WetrakrConnection:
    """The user's connection in the given state; `pending=None` accepts either."""
    connections = WetrakrConnection.objects.filter(user=authenticated_user(request))
    if pending is not None:
        connections = connections.filter(pending=pending)
    connection = connections.first()
    if connection is None:
        raise WetrakrApiError(
            status.HTTP_404_NOT_FOUND, WetrakrErrorCode.WETRAKR_NOT_CONNECTED, _('WeTrakr is not connected.')
        )
    return connection


def _require_idle(user) -> None:
    if has_active_job(user):
        raise WetrakrApiError(
            status.HTTP_409_CONFLICT, WetrakrErrorCode.WETRAKR_SYNC_BUSY, _('A WeTrakr import is already running.')
        )


def _redirect_uri(request) -> str:
    configured = getattr(settings, 'WETRAKR_REDIRECT_URI', '')
    return configured or request.build_absolute_uri(reverse('wetrakr_callback'))


def _result_redirect(result: str, reason: str = '') -> HttpResponseRedirect:
    query = {'wetrakr': result, **({'reason': reason} if reason else {})}
    return HttpResponseRedirect(f'{RESULT_PATH}?{urlencode(query)}')


class _WetrakrView(APIView):
    permission_classes = [permissions.IsAuthenticated]


class _ImportStartView(_WetrakrView):
    """An endpoint that starts an import, so it shares the upload rate limit."""

    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'data_import'


def _queue_import(job: DataTransferJob, task, *args) -> Response:
    """Queue `task` once the request commits and answer with the job it will fill."""
    transaction.on_commit(partial(task.delay, *args))
    return Response(DataTransferJobSerializer(job).data, status=status.HTTP_202_ACCEPTED)


class WetrakrStatusView(_WetrakrView):
    def get(self, request):
        connection = WetrakrConnection.objects.filter(user=authenticated_user(request)).first()
        return Response(
            {
                'configured': is_configured(),
                'connection': WetrakrConnectionSerializer(connection).data if connection else None,
            }
        )


class WetrakrAuthorizeView(_WetrakrView):
    def post(self, request):
        _require_configured()
        verifier, challenge = new_pkce_pair()
        state = secrets.token_urlsafe(24)
        request.session[SESSION_KEY] = {'state': state, 'verifier': verifier}
        return Response({'authorize_url': build_authorize_url(_redirect_uri(request), state, challenge)})


def _token_fields(tokens: TokenSet) -> dict:
    return {
        'access_token': tokens.access_token,
        'refresh_token': tokens.refresh_token,
        'access_expires_at': tokens.access_expires_at,
        'refresh_expires_at': tokens.refresh_expires_at,
        'needs_reconnect': False,
    }


def _reconnect(connection: WetrakrConnection, tokens: TokenSet) -> HttpResponseRedirect:
    """Fresh tokens for an already configured connection: resume its schedule with a full read."""
    for name, value in _token_fields(tokens).items():
        setattr(connection, name, value)
    connection.save()
    schedules = list(wetrakr_schedules(connection.user))
    for schedule in schedules:
        schedule.next_run_at = compute_next_run(schedule.run_at, timezone.now())
        schedule.last_error = ''
        schedule.sync_state = {}
        schedule.pending_sync_state = {}
        schedule.save()
    # Only one WeTrakr import runs at a time, so start just the next one due.
    first = min(schedules, key=lambda schedule: schedule.next_run_at)
    transaction.on_commit(partial(run_scheduled_import.delay, first.id))
    return _result_redirect('connected')


def _hold_for_confirmation(user, tokens: TokenSet) -> HttpResponseRedirect:
    """Keep the tokens in a pending connection until the user picks the schedule and mode."""
    WetrakrConnection.objects.update_or_create(user=user, defaults={**_token_fields(tokens), 'pending': True})
    return _result_redirect('configure')


def _callback_failure(request, pending) -> str:
    """Why the redirect back from WeTrakr cannot be honored; empty when it can."""
    if not is_configured():
        return 'not_configured'
    if request.query_params.get('error'):
        return 'denied'
    state = request.query_params.get('state') or ''
    valid = pending and request.query_params.get('code') and constant_time_compare(state, pending['state'])
    return '' if valid else 'invalid_state'


class WetrakrCallbackView(_WetrakrView):
    """Where WeTrakr sends the browser back; it always answers with a redirect to the import page."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        if not request.user.is_authenticated:
            return HttpResponseRedirect('/login')
        pending = request.session.pop(SESSION_KEY, None)
        failure = _callback_failure(request, pending)
        if failure:
            return _result_redirect('error', failure)
        try:
            tokens = exchange_code(request.query_params['code'], pending['verifier'])
        except WetrakrError:
            return _result_redirect('error', 'exchange_failed')
        user = authenticated_user(request)
        existing = WetrakrConnection.objects.filter(user=user, pending=False).first()
        if existing:
            return _reconnect(existing, tokens)
        return _hold_for_confirmation(user, tokens)


class WetrakrConfirmView(_ImportStartView):
    """Applies the schedule and mode chosen after connecting and starts the first import."""

    def post(self, request):
        connection = _connection_or_error(request, pending=True)
        serializer = WetrakrConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _require_idle(connection.user)
        if data['frequency'] == ApiImportFrequency.ONCE:
            return self._once(connection, data['import_mode'])
        return self._schedule(connection, data)

    @staticmethod
    def _once(connection: WetrakrConnection, import_mode: str) -> Response:
        job = create_job(connection.user, import_mode)
        access, refresh = encrypt_text(connection.access_token), encrypt_text(connection.refresh_token)
        connection.delete()
        return _queue_import(job, run_one_time_import, job.id, access, refresh)

    @staticmethod
    def _schedule(connection: WetrakrConnection, data: dict) -> Response:
        connection.pending = False
        connection.save(update_fields=['pending', 'updated_at'])
        schedule = RecurrentImport.objects.create(
            user=connection.user,
            source=DataTransferSource.WETRAKR,
            run_at=data['run_at'],
            import_mode=data['import_mode'],
            next_run_at=compute_next_run(data['run_at'], timezone.now()),
        )
        job = create_job(connection.user, schedule.import_mode)
        return _queue_import(job, run_scheduled_import, schedule.id, job.id)


class WetrakrSyncView(_ImportStartView):
    """Imports everything right away with the chosen mode."""

    def post(self, request):
        connection = _connection_or_error(request)
        serializer = WetrakrSyncSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _require_idle(connection.user)
        job = create_job(connection.user, serializer.validated_data['import_mode'])
        return _queue_import(job, run_manual_import, connection.id, job.id)


def _save_schedules(user, entries: list[dict]) -> None:
    """Make the user's scheduled times match `entries`, keeping the progress of the ones that stay."""
    existing = {schedule.id: schedule for schedule in wetrakr_schedules(user)}
    wetrakr_schedules(user).exclude(id__in=[entry['id'] for entry in entries if 'id' in entry]).delete()
    for entry in entries:
        schedule = existing.get(entry.get('id')) or RecurrentImport(user=user, source=DataTransferSource.WETRAKR)
        if schedule.run_at != entry['run_at']:
            schedule.run_at = entry['run_at']
            schedule.next_run_at = compute_next_run(schedule.run_at, timezone.now())
        schedule.import_mode = entry['import_mode']
        schedule.save()


class WetrakrSettingsView(_WetrakrView):
    def patch(self, request):
        connection = _connection_or_error(request)
        serializer = WetrakrSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _save_schedules(connection.user, serializer.validated_data['schedules'])
        return Response(WetrakrConnectionSerializer(connection).data)


class WetrakrConnectionView(_WetrakrView):
    """Disconnects, which also cancels a connection that was never confirmed."""

    def delete(self, request):
        connection = _connection_or_error(request, pending=None)
        revoke_tokens(connection.access_token, connection.refresh_token)
        wetrakr_schedules(connection.user).delete()
        connection.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
