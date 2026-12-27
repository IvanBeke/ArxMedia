"""The provider-neutral side of API imports: scheduling, run state and the provider registry."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any

from django.utils import timezone

from .choices import DataTransferFormat, DataTransferJobType, DataTransferSource, DataTransferStatus
from .models import DataTransferJob, RecurrentImport

ACTIVE_JOB_STATUSES = (
    DataTransferStatus.PENDING,
    DataTransferStatus.PROCESSING,
    DataTransferStatus.AWAITING_CONFIRMATION,
)
PENDING_TTL = timedelta(hours=1)
API_SOURCES = (DataTransferSource.WETRAKR, DataTransferSource.ANILIST)


@dataclass
class Snapshot:
    data: dict
    stamps: dict = field(default_factory=dict)


class ApiImportProvider:
    """What the generic tasks and views need from one API import source."""

    source: str
    connection_model: Any
    error_class: type[Exception]
    auth_error_class: type[Exception]

    def is_configured(self) -> bool:
        raise NotImplementedError

    def not_connected_message(self) -> str:
        raise NotImplementedError

    def could_not_start_message(self) -> str:
        raise NotImplementedError

    def refresh(self, connection_id: int, *, stale_access_token: str | None = None):
        """The connection with a usable access token."""
        raise NotImplementedError

    def mark_needs_reconnect(self, connection_id: int) -> None:
        self.connection_model.objects.filter(id=connection_id).update(needs_reconnect=True)

    def fetch_full(self, access_token: str) -> Snapshot:
        raise NotImplementedError

    def fetch_for_schedule(self, access_token: str, schedule: RecurrentImport) -> Snapshot:
        return self.fetch_full(access_token)

    def revoke(self, access_token: str, refresh_token: str) -> None:
        """Sources without a revoke endpoint keep this no-op."""

    def drop_stale_pending(self, now: datetime) -> None:
        """Revoke and delete connections that were never confirmed."""
        for connection in self.connection_model.objects.filter(pending=True, updated_at__lt=now - PENDING_TTL):
            self.revoke(connection.access_token, connection.refresh_token)
            connection.delete()


def get_provider(source: str) -> ApiImportProvider:
    from .tasks.anilist import anilist_provider
    from .tasks.wetrakr import wetrakr_provider

    registry: dict[str, ApiImportProvider] = {
        DataTransferSource.WETRAKR: wetrakr_provider,
        DataTransferSource.ANILIST: anilist_provider,
    }
    return registry[source]


def providers() -> Iterator[ApiImportProvider]:
    return (get_provider(source) for source in API_SOURCES)


def schedules_for(user, source: str):
    return RecurrentImport.objects.filter(user=user, source=source)


def compute_next_run(run_at: time, after: datetime) -> datetime:
    """The next local `run_at` strictly after `after`."""
    tz = timezone.get_current_timezone()
    day = after.astimezone(tz).date()
    candidate = timezone.make_aware(datetime.combine(day, run_at), tz)
    return candidate if candidate > after else timezone.make_aware(datetime.combine(day + timedelta(days=1), run_at), tz)


def has_active_job(user, source: str, *, exclude_job_id: int | None = None) -> bool:
    """A ZIP upload the user never confirmed does not count."""
    jobs = DataTransferJob.objects.filter(
        user=user,
        job_type=DataTransferJobType.IMPORT,
        source=source,
        status__in=ACTIVE_JOB_STATUSES,
    ).exclude(data_format=DataTransferFormat.ZIP, status=DataTransferStatus.AWAITING_CONFIRMATION)
    if exclude_job_id is not None:
        jobs = jobs.exclude(id=exclude_job_id)
    return jobs.exists()


def last_run(user_id: int, source: str) -> dict | None:
    """When the latest API import started, and the error of the latest finished one."""
    jobs = DataTransferJob.objects.filter(
        user_id=user_id, job_type=DataTransferJobType.IMPORT, source=source, data_format=DataTransferFormat.JSON
    ).order_by('-created_at', '-id')
    latest = jobs.first()
    if latest is None:
        return None
    finished = jobs.filter(status__in=(DataTransferStatus.DONE, DataTransferStatus.FAILED)).first()
    error = finished.error_message if finished and finished.status == DataTransferStatus.FAILED else ''
    return {'at': latest.created_at, 'error': error}


def _settled_state(schedule: RecurrentImport, pending: dict, job) -> dict:
    if job is None:
        # The outcome is unknown (the job was cleaned up): start over with a full read.
        return {}
    if job.status == DataTransferStatus.DONE:
        return pending.get('stamps') or {}
    return schedule.sync_state


def resolve_pending(schedule: RecurrentImport) -> bool:
    """Commit or drop the stamps of the previous run once its job finished. True when resolved."""
    pending = schedule.pending_sync_state or {}
    if not pending:
        return True
    job = schedule.last_job
    if job is not None and job.status in ACTIVE_JOB_STATUSES:
        return False
    schedule.sync_state = _settled_state(schedule, pending, job)
    schedule.pending_sync_state = {}
    # A queryset update does nothing if the time was removed in the meantime.
    RecurrentImport.objects.filter(id=schedule.id).update(sync_state=schedule.sync_state, pending_sync_state={})
    return True


def save_schedules(user, source: str, entries: list[dict]) -> None:
    """Make the user's scheduled times match `entries`, keeping the progress of the ones that stay."""
    existing = {schedule.id: schedule for schedule in schedules_for(user, source)}
    schedules_for(user, source).exclude(id__in=[entry['id'] for entry in entries if 'id' in entry]).delete()
    for entry in entries:
        schedule = existing.get(entry.get('id')) or RecurrentImport(user=user, source=source)
        if schedule.run_at != entry['run_at']:
            schedule.run_at = entry['run_at']
            schedule.next_run_at = compute_next_run(schedule.run_at, timezone.now())
        schedule.import_mode = entry['import_mode']
        schedule.save()
