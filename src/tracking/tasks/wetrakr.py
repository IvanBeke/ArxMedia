"""Celery tasks for WeTrakr API imports: the schedule tick and the scheduled, manual and one-time runs."""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from functools import partial

from celery import shared_task
from django.core.files.base import ContentFile
from django.utils import timezone
from django.utils.translation import gettext as _

from ..choices import (
    DataImportMode,
    DataTransferFormat,
    DataTransferJobType,
    DataTransferSource,
    DataTransferStatus,
)
from ..fields import decrypt_text
from ..import_state_machine import fail
from ..models import DataTransferJob, RecurrentImport, WetrakrConnection
from ..wetrakr_api import (
    SYNC_GROUPS,
    WetrakrAuthError,
    WetrakrClient,
    WetrakrError,
    fetch_snapshot,
    revoke_tokens,
)
from ..wetrakr_sync import (
    SyncPlan,
    compute_next_run,
    has_active_job,
    mark_needs_reconnect,
    plan_sync,
    refresh_connection_tokens,
    resolve_pending,
)
from .import_commands import ConfirmImportCommand, PrepareImportCommand
from .import_pipeline import run_import_job

logger = logging.getLogger(__name__)
PENDING_TTL = timedelta(hours=1)


@dataclass
class _Snapshot:
    data: dict
    stamps: dict = field(default_factory=dict)


@dataclass
class _Outcome:
    job: DataTransferJob | None
    stamps: dict = field(default_factory=dict)
    error: str = ''


def import_snapshot(job: DataTransferJob, snapshot: dict, import_mode: str) -> None:
    """Store the snapshot as the job's input, prepare it, confirm with the chosen mode and start applying."""
    content = json.dumps(snapshot, separators=(',', ':')).encode('utf-8')
    job.input_file.save('wetrakr-api.json', ContentFile(content), save=False)
    job.save(update_fields=['input_file', 'updated_at'])
    PrepareImportCommand(job.id).execute()
    job.refresh_from_db()
    if job.status == DataTransferStatus.AWAITING_CONFIRMATION:
        ConfirmImportCommand(job, import_mode).execute()
        run_import_job.delay(job.id)


def create_job(user, import_mode: str) -> DataTransferJob:
    return DataTransferJob.objects.create(
        user=user,
        job_type=DataTransferJobType.IMPORT,
        data_format=DataTransferFormat.JSON,
        status=DataTransferStatus.PENDING,
        source=DataTransferSource.WETRAKR,
        import_mode=import_mode,
    )


def _pending_job(job_id: int) -> DataTransferJob | None:
    return DataTransferJob.objects.filter(id=job_id, status=DataTransferStatus.PENDING).first()


def _fail_job(job: DataTransferJob | None, message: str) -> None:
    if job is not None:
        job.refresh_from_db()
        fail(job, message)


def _run_import(job: DataTransferJob | None, user, import_mode: str, fetch: Callable[[], _Snapshot]) -> _Outcome:
    """Fetch a snapshot and start importing it, creating the job after the fetch when there is none yet.

    A failure is reported in the outcome and fails the job, if one exists.
    """
    try:
        snapshot = fetch()
        job = job or create_job(user, import_mode)
        import_snapshot(job, snapshot.data, import_mode)
    except Exception as exc:
        if not isinstance(exc, WetrakrError):
            logger.exception('WeTrakr import for user %s could not start', user.id)
        message = getattr(exc, 'message', None) or str(exc) or exc.__class__.__name__
        _fail_job(job, message)
        return _Outcome(job, error=message)
    return _Outcome(job, stamps=snapshot.stamps)


def _fetch_with_refresh(connection: WetrakrConnection, fetch: Callable[[str], _Snapshot]) -> _Snapshot:
    """Run `fetch(access_token)` with a fresh token, refreshing once more if WeTrakr rejects it."""
    connection = refresh_connection_tokens(connection.id)
    try:
        return fetch(connection.access_token)
    except WetrakrAuthError:
        connection = refresh_connection_tokens(connection.id, stale_access_token=connection.access_token)
    try:
        return fetch(connection.access_token)
    except WetrakrAuthError:
        mark_needs_reconnect(connection.id)
        raise


def _fetch_everything(access_token: str) -> _Snapshot:
    return _Snapshot(fetch_snapshot(WetrakrClient(access_token), SYNC_GROUPS))


def _fetch_for_schedule(access_token: str, schedule: RecurrentImport) -> _Snapshot:
    """Mirror mode reads everything; the other modes only what moved since the schedule's last run."""
    client = WetrakrClient(access_token)
    if schedule.import_mode == DataImportMode.MIRROR_IMPORTED_SET:
        plan = SyncPlan(groups=SYNC_GROUPS)
    else:
        plan = plan_sync(schedule, client.last_activities())
    return _Snapshot(fetch_snapshot(client, plan.groups, plan.from_dates), plan.stamps)


def _drop_stale_pending(now) -> None:
    """Revoke and delete connections that were never confirmed."""
    for connection in WetrakrConnection.objects.filter(pending=True, updated_at__lt=now - PENDING_TTL):
        revoke_tokens(connection.access_token, connection.refresh_token)
        connection.delete()


@shared_task(name='tracking.dispatch_wetrakr_imports')
def dispatch_wetrakr_imports() -> dict[str, int]:
    """Beat tick: settle finished runs, then queue every scheduled import that is due."""
    resolved = 0
    for schedule in RecurrentImport.objects.select_related('last_job').exclude(pending_sync_state={}):
        resolved += resolve_pending(schedule)
    now = timezone.now()
    _drop_stale_pending(now)

    queued = 0
    due = RecurrentImport.objects.filter(
        source=DataTransferSource.WETRAKR,
        next_run_at__lte=now,
        user__wetrakr_connection__pending=False,
        user__wetrakr_connection__needs_reconnect=False,
    )
    for schedule in due:
        schedule.next_run_at = compute_next_run(schedule.run_at, now)
        schedule.save(update_fields=['next_run_at', 'updated_at'])
        run_scheduled_import.delay(schedule.id)
        queued += 1
    return {'resolved': resolved, 'queued': queued}


def _record_run(schedule: RecurrentImport, **fields) -> None:
    now = timezone.now()
    # A queryset update does nothing if the time was removed while this run was in progress.
    RecurrentImport.objects.filter(id=schedule.id).update(**fields, last_run_at=now, updated_at=now)


def _skip_reason(connection: WetrakrConnection, schedule: RecurrentImport, job: DataTransferJob | None) -> str | None:
    if connection.needs_reconnect:
        return 'disabled'
    if not resolve_pending(schedule) or has_active_job(schedule.user, exclude_job_id=job.id if job else None):
        return 'busy'
    return None


@shared_task(name='tracking.run_scheduled_import')
def run_scheduled_import(schedule_id: int, job_id: int | None = None) -> dict[str, str]:
    """`job_id` is the job already shown to the user; runs queued by the tick create theirs after fetching."""
    job = _pending_job(job_id) if job_id else None
    if job_id and job is None:
        return {'status': 'missing'}
    schedule = RecurrentImport.objects.select_related('user', 'last_job').filter(id=schedule_id).first()
    connection = WetrakrConnection.objects.filter(user_id=schedule.user_id, pending=False).first() if schedule else None
    if schedule is None or connection is None:
        _fail_job(job, _('WeTrakr is not connected.'))
        return {'status': 'missing'}
    skipped = _skip_reason(connection, schedule, job)
    if skipped:
        _fail_job(job, _('The WeTrakr import could not start.'))
        return {'status': skipped}
    fetch = partial(_fetch_with_refresh, connection, partial(_fetch_for_schedule, schedule=schedule))
    return _record_outcome(schedule, _run_import(job, schedule.user, schedule.import_mode, fetch))


def _record_outcome(schedule: RecurrentImport, outcome: _Outcome) -> dict[str, str]:
    job = outcome.job
    if outcome.error or job is None:
        _record_run(schedule, last_error=outcome.error)
        return {'status': 'error'}
    failed = job.status == DataTransferStatus.FAILED
    _record_run(
        schedule,
        last_job=job,
        last_error=job.error_message if failed else '',
        pending_sync_state={} if failed else {'stamps': outcome.stamps},
    )
    return {'status': job.status}


@shared_task(name='tracking.run_manual_import')
def run_manual_import(connection_id: int, job_id: int) -> dict[str, str]:
    """A full import asked for by the user; the scheduled times keep their own progress."""
    job = _pending_job(job_id)
    if job is None:
        return {'status': 'missing'}
    connection = WetrakrConnection.objects.filter(id=connection_id, pending=False).first()
    if connection is None:
        _fail_job(job, _('WeTrakr is not connected.'))
        return {'status': 'missing'}
    fetch = partial(_fetch_with_refresh, connection, _fetch_everything)
    _run_import(job, job.user, job.import_mode, fetch)
    return {'status': job.status}


@shared_task(name='tracking.run_one_time_import')
def run_one_time_import(job_id: int, access_token: str, refresh_token: str) -> dict[str, str]:
    """A single import with nothing stored; the token is revoked once it is done."""
    access, refresh = decrypt_text(access_token), decrypt_text(refresh_token)
    job = _pending_job(job_id)
    if job is None:
        revoke_tokens(access, refresh)
        return {'status': 'missing'}
    _run_import(job, job.user, job.import_mode, partial(_fetch_everything, access))
    revoke_tokens(access, refresh)
    return {'status': job.status}
