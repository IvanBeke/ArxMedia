"""The WeTrakr side of API imports."""

from django.utils.translation import gettext as _

from ..api_imports import ApiImportProvider, Snapshot
from ..choices import DataImportMode, DataTransferSource
from ..models import DataTransferJob, RecurrentImport, WetrakrConnection
from ..wetrakr_api import (
    SYNC_GROUPS,
    WetrakrAuthError,
    WetrakrClient,
    WetrakrError,
    fetch_snapshot,
    is_configured,
    revoke_tokens,
)
from ..wetrakr_sync import SyncPlan, plan_sync, refresh_connection_tokens
from . import api_imports
from .import_pipeline import run_import_job

__all__ = ['create_job', 'run_import_job', 'wetrakr_provider']


class WetrakrImportProvider(ApiImportProvider):
    source = DataTransferSource.WETRAKR
    connection_model = WetrakrConnection
    error_class = WetrakrError
    auth_error_class = WetrakrAuthError

    def is_configured(self) -> bool:
        return is_configured()

    def not_connected_message(self) -> str:
        return _('WeTrakr is not connected.')

    def could_not_start_message(self) -> str:
        return _('The WeTrakr import could not start.')

    def refresh(self, connection_id: int, *, stale_access_token: str | None = None):
        """A rejected refresh token stops all runs until the user reconnects."""
        try:
            return refresh_connection_tokens(connection_id, stale_access_token=stale_access_token)
        except WetrakrAuthError:
            self.mark_needs_reconnect(connection_id)
            raise

    def fetch_full(self, access_token: str) -> Snapshot:
        return Snapshot(fetch_snapshot(WetrakrClient(access_token), SYNC_GROUPS))

    def fetch_for_schedule(self, access_token: str, schedule: RecurrentImport) -> Snapshot:
        """Mirror mode reads everything; the other modes only what moved since the schedule's last run."""
        client = WetrakrClient(access_token)
        if schedule.import_mode == DataImportMode.MIRROR_IMPORTED_SET:
            plan = SyncPlan(groups=SYNC_GROUPS)
        else:
            plan = plan_sync(schedule, client.last_activities())
        return Snapshot(fetch_snapshot(client, plan.groups, plan.from_dates), plan.stamps)

    def revoke(self, access_token: str, refresh_token: str) -> None:
        revoke_tokens(access_token, refresh_token)


wetrakr_provider = WetrakrImportProvider()


def create_job(user, import_mode: str) -> DataTransferJob:
    return api_imports.create_job(user, DataTransferSource.WETRAKR, import_mode)
