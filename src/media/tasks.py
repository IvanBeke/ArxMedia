"""Celery tasks for the media catalog."""

from celery import shared_task

from .anilist import anilist
from .models import AniListMedia

AIRING_STATUSES = ('RELEASING', 'NOT_YET_RELEASED', 'HIATUS')


@shared_task(name='media.refresh_tracked_anilist_media')
def refresh_tracked_anilist_media() -> dict[str, int]:
    """Keep totals, format and release status current for tracked titles that can still change."""
    ids = list(
        AniListMedia.objects.filter(status__in=AIRING_STATUSES, entries__isnull=False)
        .values_list('anilist_id', flat=True)
        .distinct()
        .order_by('anilist_id')
    )
    return {'tracked': len(ids), 'refreshed': anilist.sync_many(ids)}
