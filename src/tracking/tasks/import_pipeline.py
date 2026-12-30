"""Import task flow: one task per media item; no task ever waits on another.

    prepare_import_job          (after upload)          -> awaiting_confirmation
    run_import_job              (after user confirms)   -> processing
      ├─ sync_import_show_metadata ×N  (only when episode ids need parent shows)
      │    └─ the last one to finish queues dispatch_import_items
      └─ dispatch_import_items  (resolve episodes, snapshot statuses)
           ├─ process_media_item ×N  (sync TMDB and TVMaze metadata for one item, apply its records)
           │    └─ the last one to finish queues finish_import_job:
           ├─ delete_missing_rows   (mirror mode only, explicit call site)
           ├─ reconcile             (canonical statuses; Up Next ready)
           └─ report + finish_apply

Each stage stores a pending counter in the job metadata; subtasks decrement it
under a row lock and the one that reaches zero starts the next stage. Every
write is an idempotent upsert, so a retried item converges to the same state.
"""

import logging

from celery import shared_task
from django.db import transaction
from django.db.models import Q
from django.utils import translation

from media.anilist import anilist, store_media
from media.models import AniListMedia, AniListMediaType

from ..choices import DataImportMode, DataTransferStatus
from ..import_engine import (
    apply_anime_manga_records,
    apply_imported_lists,
    apply_item_records,
    build_final_report,
    delete_missing_rows,
    group_by_item,
    reconcile_user_media_status,
    save_wetrakr_ids,
    touched_status_keys,
)
from ..import_records import ParsedImport
from ..import_resolution import (
    candidate_show_ids,
    episode_parent_map,
    mal_id_map,
    resolve_episode_records,
    resolve_mal_records,
)
from ..import_state_machine import fail, finish_apply, prepare_apply
from ..models import DataTransferJob, UserMediaStatus
from .import_commands import PrepareImportCommand
from .provider_registry import get_import_parser

logger = logging.getLogger(__name__)


class ImportJobCancelled(Exception):
    """Raised internally when an import is cancelled between task stages."""


def _ensure_processing(job: DataTransferJob) -> None:
    job.refresh_from_db()
    if job.status != DataTransferStatus.PROCESSING:
        raise ImportJobCancelled


def _load_parsed(job):
    content = job.input_file.read() if job.input_file else b''
    return get_import_parser(job.source, job.data_format)(content)


def _error_message(exc: Exception) -> str:
    message = getattr(exc, 'message', None) or str(exc)
    return message or exc.__class__.__name__


@shared_task(name='tracking.prepare_import_job', acks_late=True, reject_on_worker_lost=True)
def prepare_import_job(job_id: int) -> dict[str, str]:
    return PrepareImportCommand(job_id).execute()


@shared_task(name='tracking.sync_import_show_metadata', acks_late=True, reject_on_worker_lost=True)
def sync_import_show_metadata(job_id: int, tmdb_id: int) -> dict[str, str | bool]:
    """Synchronize one candidate show, then resume the import once every candidate is done."""
    from media.models import Season, TVShow
    from media.tmdb import tmdb

    if not DataTransferJob.objects.filter(id=job_id, status=DataTransferStatus.PROCESSING).exists():
        return {'status': 'cancelled'}

    counter = 'metadata_hits'
    try:
        if not (TVShow.objects.filter(tmdb_id=tmdb_id).exists() and Season.objects.filter(show__tmdb_id=tmdb_id).exists()):
            counter = 'metadata_fetches'
            tmdb.sync_tv_show(tmdb_id, recompute_user_statuses=False, use_cache=True)
    except Exception as exc:
        logger.warning('TMDB/TVMaze pre-resolution sync failed for tv %s: %s', tmdb_id, exc)
        counter = 'metadata_errors'
    finally:
        if _complete_pending(job_id, counter_deltas={counter: 1}):
            dispatch_import_items.delay(job_id)
    return {'status': 'ok' if counter != 'metadata_errors' else 'error', 'cached': counter == 'metadata_hits'}


def _start_pending(job: DataTransferJob, stage: str, pending: int, **pipeline_fields) -> None:
    metadata = dict(job.metadata or {})
    pipeline = dict(metadata.get('pipeline') or {})
    pipeline.update(pipeline_fields, stage=stage, pending=pending)
    metadata['pipeline'] = pipeline
    job.metadata = metadata
    job.save(update_fields=['metadata', 'updated_at'])


def _complete_pending(job_id: int, *, applied_delta: int = 0, progress_delta: int = 0,
                      counter_deltas: dict[str, int] | None = None) -> bool:
    """Record one finished subtask under a row lock; True only for the call that finishes the stage.

    Subtasks never block on each other: the last one to finish triggers the next stage,
    so the orchestrator never holds a worker slot while waiting.
    """
    with transaction.atomic():
        job = DataTransferJob.objects.select_for_update().filter(id=job_id).first()
        if job is None or job.status != DataTransferStatus.PROCESSING:
            return False
        pending = _mark_subtask_finished(
            job, applied_delta=applied_delta, progress_delta=progress_delta, counter_deltas=counter_deltas,
        )
    return pending == 0


def _mark_subtask_finished(job, *, applied_delta, progress_delta, counter_deltas) -> int:
    metadata = dict(job.metadata or {})
    pipeline = dict(metadata.get('pipeline') or {})
    _merge_pipeline_counters(pipeline, applied_delta=applied_delta, counter_deltas=counter_deltas)
    pending = max(int(pipeline.get('pending') or 0) - 1, 0)
    pipeline['pending'] = pending
    metadata['pipeline'] = pipeline
    job.metadata = metadata
    if progress_delta:
        job.processed_items = min(job.total_items, job.processed_items + progress_delta)
    job.save(update_fields=['metadata', 'processed_items', 'updated_at'])
    return pending


def _merge_pipeline_counters(pipeline, *, applied_delta, counter_deltas):
    if applied_delta:
        pipeline['applied'] = pipeline.get('applied', 0) + applied_delta
    if counter_deltas:
        counters = dict(pipeline.get('metadata_counters') or {})
        for name, delta in counter_deltas.items():
            counters[name] = counters.get(name, 0) + delta
        pipeline['metadata_counters'] = counters


def _load_resolved(job: DataTransferJob) -> ParsedImport:
    """Parse the upload, resolve MAL ids and attach episode records to their now-synced parent shows."""
    parsed = _load_parsed(job)
    if parsed.unresolved_mal:
        parsed = resolve_mal_records(parsed, mal_id_map(_mal_keys(parsed)))
    if not parsed.unresolved_episodes:
        return parsed
    episode_ids = {record.episode_tmdb_id for record in parsed.unresolved_episodes}
    return resolve_episode_records(parsed, episode_parent_map(episode_ids))


def _mal_keys(parsed: ParsedImport) -> set[tuple[str, int]]:
    return {(record.media_type, record.mal_id) for record in parsed.unresolved_mal if record.mal_id}


def _resolution_candidates(parsed: ParsedImport) -> tuple[int, ...]:
    """Candidate shows to sync when some episode ids cannot be matched to exactly one local show."""
    if not parsed.unresolved_episodes:
        return ()
    parent_map = episode_parent_map({record.episode_tmdb_id for record in parsed.unresolved_episodes})
    if all(len(parent_map.get(record.episode_tmdb_id, frozenset())) == 1 for record in parsed.unresolved_episodes):
        return ()
    return tuple(sorted(set(candidate_show_ids(parsed))))


@shared_task(name='tracking.run_import_job', acks_late=True, reject_on_worker_lost=True)
def run_import_job(job_id: int) -> dict[str, str]:
    """Start an import: sync candidate shows for episode resolution, or dispatch items directly."""
    job = DataTransferJob.objects.select_related('user').filter(id=job_id).first()
    if job is None:
        return {'status': 'missing'}
    if job.status != DataTransferStatus.PROCESSING:
        return {'status': job.status}

    with translation.override(job.user.language):
        try:
            return _start_import(job)
        except ImportJobCancelled:
            job.refresh_from_db()
            return {'status': job.status}
        except Exception as exc:
            fail(job, _error_message(exc))
            return {'status': job.status}


def _start_import(job: DataTransferJob) -> dict[str, str]:
    prepare_apply(job)
    _ensure_processing(job)
    parsed = _load_parsed(job)
    if parsed.unresolved_mal or _unstored_anilist_ids(parsed):
        _start_pending(job, 'resolving_anilist_ids', 1)
        resolve_anilist_ids.delay(job.id)
        return {'status': job.status}
    return _resolve_episodes(job, parsed)


def _resolve_episodes(job: DataTransferJob, parsed: ParsedImport) -> dict[str, str]:
    candidates = _resolution_candidates(parsed)
    if not candidates:
        return dispatch_import_items(job.id)
    _start_pending(
        job,
        'resolving_episodes',
        len(candidates),
        metadata_counters={'metadata_fetches': 0, 'metadata_hits': 0, 'metadata_errors': 0},
    )
    for tmdb_id in candidates:
        sync_import_show_metadata.delay(job.id, tmdb_id)
    return {'status': job.status}


@shared_task(name='tracking.resolve_anilist_ids', acks_late=True, reject_on_worker_lost=True)
def resolve_anilist_ids(job_id: int) -> dict[str, str]:
    """Look up MAL ids and fetch the titles not stored yet, then continue the import."""
    job = DataTransferJob.objects.select_related('user').filter(id=job_id).first()
    if job is None:
        return {'status': 'missing'}
    with translation.override(job.user.language):
        try:
            _ensure_processing(job)
            parsed = _load_parsed(job)
            _fetch_mal_titles(_mal_keys(parsed))
            if missing := _unstored_anilist_ids(parsed):
                anilist.sync_many(sorted(missing))
            _ensure_processing(job)
            return _resolve_episodes(job, parsed)
        except ImportJobCancelled:
            job.refresh_from_db()
            return {'status': job.status}
        except Exception as exc:
            fail(job, _error_message(exc))
            return {'status': job.status}


def _fetch_mal_titles(keys: set[tuple[str, int]]) -> None:
    # Ids already stored are asked for too: another title may share them.
    for media_type in sorted({media_type for media_type, _mal_id in keys}):
        anilist.resolve_mal_ids(media_type, sorted(mal_id for kind, mal_id in keys if kind == media_type))


def _unstored_anilist_ids(parsed: ParsedImport) -> set[int]:
    """Titles the source gave no catalog data for and that are not in the local catalog."""
    ids = {record.anilist_id for record in parsed.anime_manga() if record.anilist_id} - set(parsed.anilist_media)
    return ids - set(AniListMedia.objects.filter(anilist_id__in=ids).values_list('anilist_id', flat=True))


@shared_task(name='tracking.dispatch_import_items', acks_late=True, reject_on_worker_lost=True)
def dispatch_import_items(job_id: int) -> dict[str, str]:
    """Fan out one task per media item; the last one to finish runs finish_import_job."""
    job = DataTransferJob.objects.select_related('user').filter(id=job_id).first()
    if job is None:
        return {'status': 'missing'}
    with translation.override(job.user.language):
        try:
            return _dispatch_import_items(job)
        except ImportJobCancelled:
            job.refresh_from_db()
            return {'status': job.status}
        except Exception as exc:
            fail(job, _error_message(exc))
            return {'status': job.status}


def _dispatch_import_items(job: DataTransferJob) -> dict[str, str]:
    _ensure_processing(job)
    parsed = _load_resolved(job)
    items = group_by_item(parsed)

    preexisting = _preexisting_status_keys(job, parsed)
    # Same number the confirmation recap showed: raw units from the file.
    job.total_items = int(parsed.report.get('total_items') or 0)
    job.processed_items = 0
    job.save(update_fields=['total_items', 'processed_items', 'updated_at'])
    _start_pending(
        job,
        'syncing',
        len(items),
        applied=0,
        preexisting_statuses=sorted([list(key) for key in preexisting]),
    )

    _fan_out_items(job, items, parsed)
    job.refresh_from_db()
    return {'status': job.status}


def _fan_out_items(job, items, parsed):
    if not items:
        finish_import(job.id, parsed=parsed)
        return
    for item in items:
        process_media_item.delay(job.id, item)


def _preexisting_status_keys(job, parsed):
    """Snapshot status rows predating the import so NEW_ITEMS reconciliation
    can tell "already tracked, leave alone" from "just created, finalize"."""
    touched = touched_status_keys(parsed)
    if not touched:
        return set()
    condition = Q()
    for media_type, tmdb_id in sorted(touched):
        condition |= Q(media_type=media_type, tmdb_id=tmdb_id)
    return set(
        UserMediaStatus.objects.for_user(job.user)
        .filter(condition)
        .values_list('media_type', 'tmdb_id')
    )


@shared_task(name='tracking.finish_import_job', acks_late=True, reject_on_worker_lost=True)
def finish_import_job(job_id: int) -> dict[str, str]:
    job = DataTransferJob.objects.select_related('user').filter(id=job_id).first()
    if job is None:
        return {'status': 'missing'}
    with translation.override(job.user.language):
        try:
            finish_import(job_id, parsed=_load_resolved(job))
        except Exception as exc:
            job.refresh_from_db()
            fail(job, _error_message(exc))
    job.refresh_from_db()
    return {'status': job.status}


@shared_task(name='tracking.process_media_item', acks_late=True, reject_on_worker_lost=True)
def process_media_item(job_id: int, item: dict, recompute_status: bool = False):
    """Sync TMDB catalog data and TVMaze TV enrichment, then apply tracking records."""
    job = DataTransferJob.objects.filter(id=job_id).first()
    if job is None or job.status != DataTransferStatus.PROCESSING:
        return

    applied = 0
    sync_error = False
    try:
        if item['media_type'] in AniListMediaType.values:
            media = _anilist_item_media(item)
            applied = _apply_anime_manga_if_processing(job, media, item)
        else:
            sync_error = _sync_item_metadata(item, recompute_status)
            applied = _apply_item_if_processing(job, item)
    except Exception:
        media_id = item.get('tmdb_id') or item.get('anilist_id')
        logger.exception('Failed processing %s %s for job %s', item['media_type'], media_id, job_id)
        sync_error = True
    finally:
        _finish_item_stage(job_id, applied, len(item['records']), sync_error)


def _anilist_item_media(item: dict) -> AniListMedia:
    """The catalog row for an anime or manga item, from the source's data or AniList."""
    if item['catalog']:
        return store_media(item['catalog'])
    media = AniListMedia.objects.filter(anilist_id=item['anilist_id']).first()
    return media or anilist.sync_media(item['anilist_id'], wait=True)


def _apply_anime_manga_if_processing(job, media, item) -> int:
    job.refresh_from_db()
    if job.status != DataTransferStatus.PROCESSING:
        return 0
    return apply_anime_manga_records(job.user, media, item['records'], job.import_mode)


def _sync_item_metadata(item, recompute_status: bool) -> bool:
    """Fetch missing catalog metadata for one item; True on sync failure."""
    from media.tmdb import tmdb

    if _has_local_metadata(item['media_type'], item['tmdb_id']):
        return False
    try:
        if item['media_type'] == 'movie':
            tmdb.sync_movie(item['tmdb_id'])
        else:
            tmdb.sync_tv_show(item['tmdb_id'], recompute_user_statuses=recompute_status)
        return False
    except Exception as exc:
        # A bad id must never discard tracking data; count and continue.
        logger.warning('TMDB/TVMaze sync failed for %s %s: %s', item['media_type'], item['tmdb_id'], exc)
        return True


def _apply_item_if_processing(job, item) -> int:
    """Apply the item's tracking records, unless the job left its stage."""
    job.refresh_from_db()
    if job.status != DataTransferStatus.PROCESSING:
        return 0
    return apply_item_records(
        job.user, item['media_type'], item['tmdb_id'], item['records'], job.import_mode
    )


def _finish_item_stage(job_id: int, applied: int, record_count: int, sync_error: bool) -> None:
    # Progress tracks the file's own records: items with big histories
    # move the bar proportionally; metadata-only items add 0.
    if _complete_pending(
        job_id,
        applied_delta=applied,
        progress_delta=record_count,
        counter_deltas={'metadata_errors': 1} if sync_error else None,
    ):
        finish_import_job.delay(job_id)


def _has_local_metadata(media_type: str, tmdb_id: int) -> bool:
    from media.models import Movie, Season, TVShow

    if media_type == 'movie':
        return Movie.objects.filter(tmdb_id=tmdb_id).exists()
    if media_type in ('tv', 'episode'):
        # A show without seasons was never fully synced; re-fetch so episodes
        # (Up Next) are available after the import.
        return (
            TVShow.objects.filter(tmdb_id=tmdb_id).exists()
            and Season.objects.filter(show__tmdb_id=tmdb_id).exists()
        )
    return False


def finish_import(job_id: int, parsed: ParsedImport | None = None):
    """Mirror deletions, reconcile canonical statuses, write report, finish."""
    job = DataTransferJob.objects.get(id=job_id)
    if job.status != DataTransferStatus.PROCESSING:
        return
    parsed = parsed or _load_parsed(job)
    pipeline = dict((job.metadata or {}).get('pipeline') or {})
    pipeline['stage'] = 'finalizing'

    import_mode = job.import_mode
    with transaction.atomic():
        deleted = {}
        if import_mode == DataImportMode.MIRROR_IMPORTED_SET:
            deleted = delete_missing_rows(job.user, parsed)
        applied_lists = apply_imported_lists(job.user, parsed, import_mode)

    preexisting = {tuple(key) for key in pipeline.get('preexisting_statuses') or []}
    reconcile_user_media_status(job.user, parsed, import_mode, preexisting)
    save_wetrakr_ids(parsed.wetrakr_ids)

    report = build_final_report(
        job,
        parsed,
        applied_count=pipeline.get('applied', 0),
        list_counts=applied_lists,
        metadata_state=pipeline.get('metadata_counters') or {},
    )
    report['deleted'] = deleted
    report['deleted_total'] = sum(deleted.values())
    metadata = dict(job.metadata or {})
    metadata['report'] = report
    metadata.update(report)
    metadata.pop('pipeline', None)
    job.metadata = metadata
    job.processed_items = job.total_items
    job.save(update_fields=['processed_items', 'metadata', 'updated_at'])
    finish_apply(job)
