"""Views shared by the API imports. Each source subclasses them with its provider and OAuth details."""

import secrets
from functools import partial
from urllib.parse import urlencode

from django.db import transaction
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from rest_framework import permissions, status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from accounts.authentication import authenticated_user

from ..api_imports import ApiImportProvider, compute_next_run, has_active_job, save_schedules, schedules_for
from ..choices import ApiImportFrequency
from ..fields import encrypt_text
from ..models import DataTransferJob, RecurrentImport
from ..serializers import (
    ApiImportConfirmSerializer,
    ApiImportSettingsSerializer,
    ApiImportSyncSerializer,
    DataTransferJobSerializer,
)
from ..tasks.api_imports import create_job, run_manual_import, run_one_time_import, run_scheduled_import

RESULT_PATH = '/data'


class ApiImportError(APIException):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(detail={'error_code': code, 'detail': message}, code=code)
        self.status_code = status_code


class ApiImportView(APIView):
    """Base for one source's endpoints; each source sets these through a mixin."""

    permission_classes = [permissions.IsAuthenticated]
    provider: ApiImportProvider
    connection_serializer: type
    not_configured_code: str
    not_connected_code: str
    busy_code: str

    def not_configured_message(self) -> str:
        raise NotImplementedError

    def busy_message(self) -> str:
        raise NotImplementedError

    def require_configured(self) -> None:
        if not self.provider.is_configured():
            raise ApiImportError(
                status.HTTP_503_SERVICE_UNAVAILABLE, self.not_configured_code, self.not_configured_message()
            )

    def connection_or_error(self, request, pending: bool | None = False):
        """The user's connection in the given state; `pending=None` accepts either."""
        connections = self.provider.connection_model.objects.filter(user=authenticated_user(request))
        if pending is not None:
            connections = connections.filter(pending=pending)
        connection = connections.first()
        if connection is None:
            raise ApiImportError(
                status.HTTP_404_NOT_FOUND, self.not_connected_code, self.provider.not_connected_message()
            )
        return connection

    def require_idle(self, user) -> None:
        if has_active_job(user, self.provider.source):
            raise ApiImportError(status.HTTP_409_CONFLICT, self.busy_code, self.busy_message())


class ImportStartView(ApiImportView):
    """An endpoint that starts an import, so it shares the upload rate limit."""

    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'data_import'


def _queue_import(job: DataTransferJob, task, *args) -> Response:
    """Queue `task` once the request commits and answer with the job it will fill."""
    transaction.on_commit(partial(task.delay, *args))
    return Response(DataTransferJobSerializer(job).data, status=status.HTTP_202_ACCEPTED)


class StatusView(ApiImportView):
    def get(self, request):
        connection = self.provider.connection_model.objects.filter(user=authenticated_user(request)).first()
        return Response(
            {
                'configured': self.provider.is_configured(),
                'connection': self.connection_serializer(connection).data if connection else None,
            }
        )


class AuthorizeView(ApiImportView):
    session_key: str

    def authorization(self, request, state: str) -> tuple[str, dict]:
        """The URL to send the browser to, and anything else the callback needs from the session."""
        raise NotImplementedError

    def post(self, request):
        self.require_configured()
        state = secrets.token_urlsafe(24)
        authorize_url, extra = self.authorization(request, state)
        request.session[self.session_key] = {'state': state, **extra}
        return Response({'authorize_url': authorize_url})


class CallbackView(ApiImportView):
    """Where the source sends the browser back; it always answers with a redirect to the import page."""

    permission_classes = [permissions.AllowAny]
    session_key: str
    result_param: str

    def connection_fields(self, request, pending: dict) -> dict:
        """Exchange the code for the fields of the connection; raises the provider's error."""
        raise NotImplementedError

    def result_redirect(self, result: str, reason: str = '') -> HttpResponseRedirect:
        query = {self.result_param: result, **({'reason': reason} if reason else {})}
        return HttpResponseRedirect(f'{RESULT_PATH}?{urlencode(query)}')

    def get(self, request):
        if not request.user.is_authenticated:
            return HttpResponseRedirect('/login')
        pending = request.session.pop(self.session_key, None)
        failure = self._failure(request, pending)
        if failure:
            return self.result_redirect('error', failure)
        try:
            fields = self.connection_fields(request, pending)
        except self.provider.error_class:
            return self.result_redirect('error', 'exchange_failed')
        fields['needs_reconnect'] = False
        user = authenticated_user(request)
        existing = self.provider.connection_model.objects.filter(user=user, pending=False).first()
        if existing:
            return self._reconnect(existing, fields)
        # The tokens wait in a pending connection until the user picks the schedule and mode.
        self.provider.connection_model.objects.update_or_create(user=user, defaults={**fields, 'pending': True})
        return self.result_redirect('configure')

    def _failure(self, request, pending) -> str:
        """Why the redirect back cannot be honored; empty when it can."""
        if not self.provider.is_configured():
            return 'not_configured'
        if request.query_params.get('error'):
            return 'denied'
        state = request.query_params.get('state') or ''
        valid = pending and request.query_params.get('code') and constant_time_compare(state, pending['state'])
        return '' if valid else 'invalid_state'

    def _reconnect(self, connection, fields: dict) -> HttpResponseRedirect:
        """Fresh tokens for an already configured connection: resume its schedule with a full read."""
        for name, value in fields.items():
            setattr(connection, name, value)
        connection.save()
        schedules = list(schedules_for(connection.user, self.provider.source))
        for schedule in schedules:
            schedule.next_run_at = compute_next_run(schedule.run_at, timezone.now())
            schedule.last_error = ''
            schedule.sync_state = {}
            schedule.pending_sync_state = {}
            schedule.save()
        if schedules:
            # Only one import per source runs at a time, so start just the next one due.
            first = min(schedules, key=lambda schedule: schedule.next_run_at)
            transaction.on_commit(partial(run_scheduled_import.delay, first.id))
        return self.result_redirect('connected')


def redirect_uri(request, configured: str, url_name: str) -> str:
    return configured or request.build_absolute_uri(reverse(url_name))


class ConfirmView(ImportStartView):
    """Applies the schedule and mode chosen after connecting and starts the first import."""

    def post(self, request):
        connection = self.connection_or_error(request, pending=True)
        serializer = ApiImportConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        self.require_idle(connection.user)
        if data['frequency'] == ApiImportFrequency.ONCE:
            return self._once(connection, data['import_mode'])
        return self._schedule(connection, data)

    def _once(self, connection, import_mode: str) -> Response:
        job = create_job(connection.user, self.provider.source, import_mode)
        access = encrypt_text(connection.access_token)
        refresh = encrypt_text(connection.refresh_token) if connection.refresh_token else ''
        connection.delete()
        return _queue_import(job, run_one_time_import, job.id, access, refresh, job.source)

    def _schedule(self, connection, data: dict) -> Response:
        connection.pending = False
        connection.save(update_fields=['pending', 'updated_at'])
        schedule = RecurrentImport.objects.create(
            user=connection.user,
            source=self.provider.source,
            run_at=data['run_at'],
            import_mode=data['import_mode'],
            next_run_at=compute_next_run(data['run_at'], timezone.now()),
        )
        job = create_job(connection.user, self.provider.source, schedule.import_mode)
        return _queue_import(job, run_scheduled_import, schedule.id, job.id)


class SyncView(ImportStartView):
    """Imports everything right away with the chosen mode."""

    def post(self, request):
        connection = self.connection_or_error(request)
        serializer = ApiImportSyncSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.require_idle(connection.user)
        job = create_job(connection.user, self.provider.source, serializer.validated_data['import_mode'])
        return _queue_import(job, run_manual_import, connection.id, job.id)


class SettingsView(ApiImportView):
    def patch(self, request):
        connection = self.connection_or_error(request)
        serializer = ApiImportSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        save_schedules(connection.user, self.provider.source, serializer.validated_data['schedules'])
        return Response(self.connection_serializer(connection).data)


class ConnectionView(ApiImportView):
    """Disconnects, which also cancels a connection that was never confirmed."""

    def revoke(self, connection) -> None:
        """Sources that can revoke the token do it here."""

    def delete(self, request):
        connection = self.connection_or_error(request, pending=None)
        self.revoke(connection)
        schedules_for(connection.user, self.provider.source).delete()
        connection.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


__all__ = [
    'ApiImportError',
    'ApiImportView',
    'AuthorizeView',
    'CallbackView',
    'ConfirmView',
    'ConnectionView',
    'SettingsView',
    'StatusView',
    'SyncView',
    'redirect_uri',
]
