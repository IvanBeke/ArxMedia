import logging
from datetime import date, timedelta

from celery import shared_task
from django.db.models import Count, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone

from media.models import Episode, Movie, TVShow
from media.signals import suppress_episode_signals
from media.tmdb import TMDBNotFoundError, tmdb

from ..choices import DataTransferJobType, DataTransferStatus, MediaType, WatchEntryMediaType
from ..models import DataTransferJob, UserMediaStatus, WatchEntry
from ..status_sync import rebuild_episode_chain, refresh_all_statuses_for_show, refresh_show_status
from ..wetrakr_sync import retry_failed_sends

logger = logging.getLogger(__name__)


def _fetch_changed_tmdb_ids(fetch_page) -> set[int]:
    changed_ids: set[int] = set()
    page = 1
    total_pages = 1

    while page <= total_pages:
        payload = fetch_page(page) or {}
        for item in payload.get('results', []):
            tmdb_id = item.get('id')
            if isinstance(tmdb_id, int):
                changed_ids.add(tmdb_id)

        total_pages = int(payload.get('total_pages') or 1)
        page += 1

    return changed_ids


@shared_task(name='tracking.retry_wetrakr_sends')
def retry_wetrakr_sends() -> None:
    retry_failed_sends()


@shared_task(name="tracking.heartbeat")
def heartbeat() -> dict[str, str]:
    now = timezone.now().isoformat()
    return {"status": "ok", "timestamp": now}


@shared_task(name='tracking.cleanup_data_transfer_jobs')
def cleanup_data_transfer_jobs() -> dict[str, int]:
    """Daily retention: file-less export rows are removed, and imports older
    than a week are removed together with their uploaded files. Live
    (processing) jobs are never touched."""
    terminal_statuses = (
        DataTransferStatus.DONE,
        DataTransferStatus.FAILED,
        DataTransferStatus.CANCELLED,
    )
    fileless_exports = DataTransferJob.objects.filter(
        job_type=DataTransferJobType.EXPORT,
        status__in=terminal_statuses,
    ).filter(Q(output_file='') | Q(output_file__isnull=True))
    exports_removed = fileless_exports.count()
    fileless_exports.delete()

    cutoff = timezone.now() - timedelta(days=7)
    old_imports = DataTransferJob.objects.filter(
        job_type=DataTransferJobType.IMPORT, created_at__lt=cutoff,
    ).exclude(status=DataTransferStatus.PROCESSING)
    imports_removed = 0
    for job in old_imports.iterator():
        if job.input_file:
            job.input_file.delete(save=False)
        job.delete()
        imports_removed += 1
    return {'exports_removed': exports_removed, 'imports_removed': imports_removed}


@shared_task(name='tracking.sync_tmdb_changed_items')
def sync_tmdb_changed_items() -> dict[str, int | str]:
    end_date = timezone.localdate()
    start_date = end_date - timedelta(days=1)
    return sync_tmdb_changed_items_for_window(start_date, end_date)


@shared_task(name='tracking.refresh_show_status_for_user')
def refresh_show_status_for_user(tmdb_id: int, user_id: int) -> dict[str, int]:
    refresh_show_status(user_id, tmdb_id)
    return {
        'tmdb_id': tmdb_id,
        'user_id': user_id,
    }


@shared_task(name='tracking.refresh_released_episode_progress')
def refresh_released_episode_progress() -> dict[str, int]:
    """Queue a status refresh for every tracked show whose stored released-episode total is out of date.

    Progress counts only released episodes, so an episode airing changes the total without any write
    to the show, its episodes or the user's watch entries.
    """
    live_total = Subquery(
        Episode.objects.filter(season__show__tmdb_id=OuterRef('tmdb_id')).filter(Episode.released_q())
        .values('season__show__tmdb_id').annotate(total=Count('id')).values('total')[:1]
    )
    stale = list(
        UserMediaStatus.objects.shows()
        .annotate(live_total=Coalesce(live_total, 0))
        .exclude(total_episodes=F('live_total'))
        .values_list('tmdb_id', 'user_id')
    )
    for tmdb_id, user_id in stale:
        refresh_show_status_for_user.delay(tmdb_id, user_id)
    return {'queued': len(stale)}


@shared_task(name='tracking.sync_show_episode_credits')
def sync_show_episode_credits(
    tmdb_id: int, season_numbers: list[int] | None = None, use_cache: bool = False,
) -> dict[str, int | str]:
    show = TVShow.objects.filter(tmdb_id=int(tmdb_id)).first()
    if show is None:
        logger.info('Skipping episode credits sync; tv %s not found locally.', tmdb_id)
        return {'status': 'missing', 'tmdb_id': int(tmdb_id)}

    synced, failures = tmdb.sync_show_episode_credits(show, use_cache=use_cache, season_numbers=season_numbers)

    return {
        'status': 'ok',
        'tmdb_id': int(tmdb_id),
        'episode_credits_synced': synced,
        'episode_credit_failures': failures,
    }


@shared_task(name='tracking.cleanup_removed_episodes')
def cleanup_removed_episodes(tmdb_id: int, season_number: int, episode_numbers: list[int]) -> dict[str, int | list[int]]:
    """Delete episodes TMDB no longer returns, keeping any that a user has watched."""
    watched = set(
        WatchEntry.objects.for_show(tmdb_id)
        .filter(season_number=season_number, episode_number__in=episode_numbers)
        .values_list('episode_number', flat=True)
    )
    if watched:
        logger.info('Keeping removed episodes %s of tv %s season %s: they have watch entries.', sorted(watched), tmdb_id, season_number)

    deleted = 0
    removable = [number for number in episode_numbers if number not in watched]
    if removable:
        with suppress_episode_signals():
            _, per_model = Episode.objects.filter(
                season__show__tmdb_id=tmdb_id,
                season__season_number=season_number,
                episode_number__in=removable,
            ).delete()
        deleted = per_model.get(Episode._meta.label, 0)
    if deleted:
        rebuild_episode_chain(tmdb_id)
        refresh_all_statuses_for_show(tmdb_id)

    return {
        'tmdb_id': tmdb_id,
        'season_number': season_number,
        'deleted': deleted,
        'kept': sorted(watched),
    }


@shared_task(name='tracking.sync_tmdb_metadata_item')
def sync_tmdb_metadata_item(media_type: str, tmdb_id: int) -> dict[str, int | str]:
    try:
        if media_type == MediaType.MOVIE:
            tmdb.sync_movie(int(tmdb_id), use_cache=False)
        elif media_type in {MediaType.TV, WatchEntryMediaType.EPISODE}:
            tmdb.sync_tv_show(int(tmdb_id), use_cache=False)
            sync_show_episode_credits.delay(int(tmdb_id), None, False)
        else:
            return {
                'status': 'skipped',
                'media_type': media_type,
                'tmdb_id': int(tmdb_id),
            }

        return {
            'status': 'ok',
            'media_type': media_type,
            'tmdb_id': int(tmdb_id),
        }
    except TMDBNotFoundError:
        logger.info('TMDB metadata not found for %s %s; skipping.', media_type, tmdb_id)
        return {
            'status': 'not_found',
            'media_type': media_type,
            'tmdb_id': int(tmdb_id),
        }


def sync_tmdb_changed_items_for_window(start_date: date, end_date: date) -> dict[str, int | str]:
    """Queue one sync task per locally stored movie/show that TMDB reports as changed in the window.

    Per-item tasks run in parallel across workers, and one slow or failing item no longer
    stalls or aborts the rest of the sweep.
    """
    start_date_str = start_date.isoformat()
    end_date_str = end_date.isoformat()

    movie_changed_ids = _fetch_changed_tmdb_ids(
        lambda page: tmdb.get_movie_changes(start_date_str, end_date_str, page=page, use_cache=False)
    )
    tv_changed_ids = _fetch_changed_tmdb_ids(
        lambda page: tmdb.get_tv_changes(start_date_str, end_date_str, page=page, use_cache=False)
    )

    local_movie_ids = sorted(Movie.objects.filter(tmdb_id__in=movie_changed_ids).values_list('tmdb_id', flat=True))
    local_tv_ids = sorted(TVShow.objects.filter(tmdb_id__in=tv_changed_ids).values_list('tmdb_id', flat=True))
    for tmdb_id in local_movie_ids:
        sync_tmdb_metadata_item.delay(MediaType.MOVIE, tmdb_id)
    for tmdb_id in local_tv_ids:
        sync_tmdb_metadata_item.delay(MediaType.TV, tmdb_id)

    return {
        'window_start': start_date_str,
        'window_end': end_date_str,
        'movie_changed_total': len(movie_changed_ids),
        'tv_changed_total': len(tv_changed_ids),
        'movies_queued': len(local_movie_ids),
        'tv_queued': len(local_tv_ids),
    }
