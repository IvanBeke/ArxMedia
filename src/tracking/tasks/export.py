import io
import json
import zipfile

from celery import shared_task
from django.core.files.base import ContentFile
from django.utils import timezone, translation

from ..choices import DataTransferStatus
from ..models import AnimeMangaEntry, CustomList, DataTransferJob, Rating, UserMediaStatus, WatchEntry


@shared_task(name='tracking.export_user_data')
def export_user_data(job_id: int) -> dict[str, str]:
    job = DataTransferJob.objects.select_related('user').get(id=job_id)
    with translation.override(job.user.language):
        return _export(job)


def _export(job: DataTransferJob) -> dict[str, str]:
    job.status = DataTransferStatus.PROCESSING
    job.save(update_fields=['status', 'updated_at'])

    try:
        user = job.user
        watch_history = list(WatchEntry.objects.filter(user=user).values())
        watchlist = [
            {
                'media_type': item.media_type,
                'tmdb_id': item.tmdb_id,
                'plan_to_watch_at': item.plan_to_watch_at.isoformat() if item.plan_to_watch_at else None,
            }
            for item in UserMediaStatus.objects.for_user(user).planning()
        ]
        dropped = [
            {
                'media_type': item.media_type,
                'tmdb_id': item.tmdb_id,
                'dropped_at': item.dropped_at.isoformat() if item.dropped_at else None,
                'status_changed_at': item.status_changed_at.isoformat() if item.status_changed_at else None,
            }
            for item in UserMediaStatus.objects.for_user(user).dropped()
        ]
        ratings = list(Rating.objects.filter(user=user).values())
        lists = [
            {
                'name': custom_list.name,
                'description': custom_list.description,
                'privacy': custom_list.privacy,
                'items': [
                    {
                        'media_type': item.media_type,
                        'tmdb_id': item.tmdb_id,
                        'added_at': item.added_at.isoformat(),
                        'custom_order': item.custom_order,
                    }
                    for item in custom_list.items.all()
                ],
            }
            for custom_list in CustomList.objects.filter(user=user).prefetch_related('items')
        ]
        anime_manga = [
            {
                'media_type': entry.media.media_type,
                'anilist_id': entry.media.anilist_id,
                'mal_id': entry.media.mal_id,
                'status': entry.status,
                'progress': entry.progress,
                'progress_volumes': entry.progress_volumes,
                'score': entry.score,
                'started_on': entry.started_on,
                'completed_on': entry.completed_on,
                'source_updated_at': entry.source_updated_at,
                'created_at': entry.created_at,
                'updated_at': entry.updated_at,
            }
            for entry in AnimeMangaEntry.objects.filter(user=user).select_related('media').order_by('id')
        ]
        payload = {
            'watch_history': watch_history,
            'watchlist': watchlist,
            'ratings': ratings,
            'dropped': dropped,
            'lists': lists,
            'anime_manga': anime_manga,
        }
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            for collection, records in payload.items():
                raw = json.dumps(records, default=str, indent=2)
                archive.writestr(f'{collection}.json', raw.encode('utf-8'))
        stamp = timezone.localtime(timezone.now()).strftime('%Y_%m_%d_%H_%M')
        filename = f'arxmedia_export_{user.username}_{stamp}.zip'
        job.output_file.save(filename, ContentFile(buffer.getvalue()), save=False)
        job.status = DataTransferStatus.DONE
        job.total_items = len(watch_history) + len(watchlist) + len(ratings) + len(dropped) + len(anime_manga) + sum(
            1 + len(custom_list['items']) for custom_list in lists
        )
        job.processed_items = job.total_items
        job.error_message = ''
        job.save()
        return {'status': DataTransferStatus.DONE}
    except Exception as exc:
        job.status = DataTransferStatus.FAILED
        job.error_message = str(exc)
        job.save(update_fields=['status', 'error_message', 'updated_at'])
        return {'status': DataTransferStatus.FAILED}
