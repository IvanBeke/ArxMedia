"""Celery tasks shared by every API import: the schedule tick and the scheduled, manual and one-time runs."""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial

from celery import shared_task
from django.core.files.base import ContentFile
from django.utils import timezone

from ..api_imports import (
    ApiImportProvider,
    Snapshot,
    compute_next_run,
    get_provider,
    has_active_job,
    providers,
    resolve_pending,
)
from ..choices import DataTransferFormat, DataTransferJobType, DataTransferSource, DataTransferStatus
from ..fields import decrypt_text
from ..import_state_machine import fail
from ..models import DataTransferJob, RecurrentImport
from .import_commands import ConfirmImportCommand, PrepareImportCommand
from .import_pipeline import run_import_job

logger = logging.getLogger(__name__)


@dataclass
class _Outcome:
    job: DataTransferJob | None
    stamps: dict = field(default_factory=dict)
    error: str = ''


def import_snapshot(job: DataTransferJob, snapshot: dict, import_mode: str) -> None:
    """Store the snapshot as the job's input, prepare it, confirm with the chosen mode and start applying."""
    content = json.dumps(snapshot, separators=(',', ':')).encode('utf-8')
    job.input_file.save(f'{job.source}-api.json', ContentFile(content), save=False)
    job.save(update_fields=['input_file', 'updated_at'])
    PrepareImportCommand(job.id).execute()
    job.refresh_from_db()
    if job.status == DataTransferStatus.AWAITING_CONFIRMATION:
        ConfirmImportCommand(job, import_mode).execute()
        run_import_job.delay(job.id)


def create_job(user, source: str, import_mode: str) -> DataTransferJob:
    return DataTransferJob.objects.create(
        user=user,
        job_type=DataTransferJobType.IMPORT,
        data_format=DataTransferFormat.JSON,
        status=DataTransferStatus.PENDING,
        source=source,
        import_mode=import_mode,
    )


def _pending_job(job_id: int) -> DataTransferJob | None:
    return DataTransferJob.objects.filter(id=job_id, status=DataTransferStatus.PENDING).first()


def _fail_job(job: DataTransferJob | None, message: str) -> None:
    if job is not None:
        job.refresh_from_db()
        fail(job, message)


def _run_import(
    provider: ApiImportProvider, job: DataTransferJob | None, user, import_mode: str, fetch: Callable[[], Snapshot]
) -> _Outcome:
    """Fetch a snapshot and start importing it, creating the job after the fetch when there is none yet.

    A failure is reported in the outcome and fails the job, if one exists.
    """
    try:
        snapshot = fetch()
        job = job or create_job(user, provider.source, import_mode)
        import_snapshot(job, snapshot.data, import_mode)
    except Exception as exc:
        if not isinstance(exc, provider.error_class):
            logger.exception('%s import for user %s could not start', provider.source, user.id)
        message = getattr(exc, 'message', None) or str(exc) or exc.__class__.__name__
        _fail_job(job, message)
        return _Outcome(job, error=message)
    return _Outcome(job, stamps=snapshot.stamps)


def _fetch_with_refresh(provider: ApiImportProvider, connection, fetch: Callable[[str], Snapshot]) -> Snapshot:
    """Run `fetch(access_token)` with a fresh token, refreshing once more if the source rejects it."""
    connection = provider.refresh(connection.id)
    try:
        return fetch(connection.access_token)
    except provider.auth_error_class:
        connection = provider.refresh(connection.id, stale_access_token=connection.access_token)
    try:
        return fetch(connection.access_token)
    except provider.auth_error_class:
        provider.mark_needs_reconnect(connection.id)
        raise


@shared_task(name='tracking.dispatch_api_imports')
def dispatch_api_imports() -> dict[str, int]:
    """Beat tick: settle finished runs, then queue every scheduled import that is due."""
    resolved = 0
    for schedule in RecurrentImport.objects.select_related('last_job').exclude(pending_sync_state={}):
        resolved += resolve_pending(schedule)
    now = timezone.now()

    queued = 0
    for provider in providers():
        provider.drop_stale_pending(now)
        connection = f'user__{provider.source}_connection'
        due = RecurrentImport.objects.filter(
            source=provider.source,
            next_run_at__lte=now,
            **{f'{connection}__pending': False, f'{connection}__needs_reconnect': False},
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


def _skip_reason(connection, schedule: RecurrentImport, job: DataTransferJob | None) -> str | None:
    if connection.needs_reconnect:
        return 'disabled'
    busy = not resolve_pending(schedule) or has_active_job(
        schedule.user, schedule.source, exclude_job_id=job.id if job else None
    )
    return 'busy' if busy else None


def _schedule_context(schedule_id: int, job: DataTransferJob | None):
    """The schedule, its provider and confirmed connection; each is None when unavailable."""
    schedule = RecurrentImport.objects.select_related('user', 'last_job').filter(id=schedule_id).first()
    source = schedule.source if schedule else (job.source if job else None)
    provider = get_provider(source) if source else None
    connection = None
    if schedule is not None and provider is not None:
        connection = provider.connection_model.objects.filter(user_id=schedule.user_id, pending=False).first()
    return schedule, provider, connection


@shared_task(name='tracking.run_scheduled_import')
def run_scheduled_import(schedule_id: int, job_id: int | None = None) -> dict[str, str]:
    """`job_id` is the job already shown to the user; runs queued by the tick create theirs after fetching."""
    job = _pending_job(job_id) if job_id else None
    if job_id and job is None:
        return {'status': 'missing'}
    schedule, provider, connection = _schedule_context(schedule_id, job)
    if provider is None:
        return {'status': 'missing'}
    if schedule is None or connection is None:
        _fail_job(job, provider.not_connected_message())
        return {'status': 'missing'}
    skipped = _skip_reason(connection, schedule, job)
    if skipped:
        _fail_job(job, provider.could_not_start_message())
        return {'status': skipped}
    fetch = partial(
        _fetch_with_refresh, provider, connection, partial(provider.fetch_for_schedule, schedule=schedule)
    )
    return _record_outcome(schedule, _run_import(provider, job, schedule.user, schedule.import_mode, fetch))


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
    provider = get_provider(job.source)
    connection = provider.connection_model.objects.filter(id=connection_id, pending=False).first()
    if connection is None:
        _fail_job(job, provider.not_connected_message())
        return {'status': 'missing'}
    fetch = partial(_fetch_with_refresh, provider, connection, provider.fetch_full)
    _run_import(provider, job, job.user, job.import_mode, fetch)
    return {'status': job.status}


@shared_task(name='tracking.run_one_time_import')
def run_one_time_import(
    job_id: int, access_token: str, refresh_token: str, source: str = DataTransferSource.WETRAKR
) -> dict[str, str]:
    """A single import with nothing stored; the token is revoked once it is done, where the source can."""
    access = decrypt_text(access_token)
    refresh = decrypt_text(refresh_token) if refresh_token else ''
    job = DataTransferJob.objects.filter(id=job_id).first()
    # The source comes with the task, so a deleted job can't send a token to the wrong service.
    provider = get_provider(source)
    if job is None or job.status != DataTransferStatus.PENDING:
        provider.revoke(access, refresh)
        return {'status': 'missing'}
    _run_import(provider, job, job.user, job.import_mode, partial(provider.fetch_full, access))
    provider.revoke(access, refresh)
    return {'status': job.status}
