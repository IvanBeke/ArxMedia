"""Anime and manga rows of a Yamtrack CSV."""

from django.utils import timezone
from django.utils.translation import gettext as _

from ...choices import AnimeMangaStatus
from ...import_metadata import _parse_watched_at, _safe_int
from ...import_records import AnimeMangaRecord

YAMTRACK_ANIME_MANGA_STATUS_MAP = {
    'Planning': AnimeMangaStatus.PLANNING,
    'In progress': AnimeMangaStatus.CURRENT,
    'Completed': AnimeMangaStatus.COMPLETED,
    'Paused': AnimeMangaStatus.PAUSED,
    'Dropped': AnimeMangaStatus.DROPPED,
}


class YamtrackRowError(Exception):
    def __init__(self, code: str, message: str, column: str, counter: str = ''):
        super().__init__(message)
        self.code = code
        self.message = message
        self.column = column
        self.counter = counter


def _local_date(value):
    moment = _parse_watched_at(value)
    return timezone.localdate(moment) if moment else None


def anime_manga_record(row: dict, media_type: str, score: int | None) -> AnimeMangaRecord:
    """The record of one row; MAL rows carry no AniList id until it is resolved."""
    source = (row.get('source') or '').strip().lower()
    if source not in ('anilist', 'mal'):
        raise YamtrackRowError(
            'unsupported_source',
            _('Only anime and manga rows with source mal or anilist can be imported.'),
            'source',
            'skipped_unsupported_source',
        )
    status = YAMTRACK_ANIME_MANGA_STATUS_MAP.get((row.get('status') or '').strip())
    if not status:
        raise YamtrackRowError(
            'invalid_status', _('The row uses a status that cannot be imported.'), 'status', 'skipped_invalid_status'
        )
    media_id = _safe_int(row.get('media_id'))
    if not media_id:
        raise YamtrackRowError('missing_media_id', _('The row does not contain a media ID.'), 'media_id')
    return AnimeMangaRecord(
        media_type=media_type,
        anilist_id=media_id if source == 'anilist' else None,
        mal_id=media_id if source == 'mal' else None,
        status=status,
        progress=max(_safe_int(row.get('progress')) or 0, 0),
        score=score,
        started_on=_local_date(row.get('start_date')),
        completed_on=_local_date(row.get('end_date')),
        status_at=next(
            (moment for column in ('progressed_at', 'end_date', 'start_date', 'created_at')
             if (moment := _parse_watched_at(row.get(column)))),
            None,
        ),
        created_at=_parse_watched_at(row.get('created_at')),
        origin='yamtrack.csv',
    )
