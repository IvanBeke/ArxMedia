"""The AniList side of API imports. AniList has no change feed, so every run reads everything."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from media.anilist import AniListAuthError, AniListError

from ..anilist_api import fetch_snapshot, is_configured, refresh_tokens
from ..api_imports import ApiImportProvider, Snapshot
from ..choices import DataTransferSource
from ..models import AniListConnection

REFRESH_MARGIN = timedelta(days=7)


class AniListImportProvider(ApiImportProvider):
    source = DataTransferSource.ANILIST
    connection_model = AniListConnection
    error_class = AniListError
    auth_error_class = AniListAuthError

    def is_configured(self) -> bool:
        return is_configured()

    def not_connected_message(self) -> str:
        return _('AniList is not connected.')

    def could_not_start_message(self) -> str:
        return _('The AniList import could not start.')

    def refresh(self, connection_id: int, *, stale_access_token: str | None = None):
        """AniList issues no refresh tokens today; one is used if it ever does.

        Without one, an expired or rejected token needs the user to connect again.
        """
        try:
            with transaction.atomic():
                connection = AniListConnection.objects.select_for_update().get(id=connection_id)
                if stale_access_token is None or connection.access_token == stale_access_token:
                    _renew_if_due(connection, rejected=stale_access_token is not None)
                return connection
        except AniListAuthError:
            self.mark_needs_reconnect(connection_id)
            raise

    def fetch_full(self, access_token: str) -> Snapshot:
        return Snapshot(fetch_snapshot(access_token))


def _renew_if_due(connection: AniListConnection, *, rejected: bool) -> None:
    remaining = connection.access_expires_at - timezone.now()
    if not rejected and remaining > REFRESH_MARGIN:
        return
    if not connection.refresh_token:
        if rejected or remaining <= timedelta(0):
            raise AniListAuthError(_('The AniList connection expired. Connect again.'))
        return
    tokens = refresh_tokens(connection.refresh_token)
    connection.access_token = tokens.access_token
    connection.refresh_token = tokens.refresh_token
    connection.access_expires_at = tokens.access_expires_at
    connection.save(update_fields=['access_token', 'refresh_token', 'access_expires_at', 'updated_at'])


anilist_provider = AniListImportProvider()
