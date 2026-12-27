"""AniList API snapshot import provider: pure parsing only (no DB/AniList access).

The snapshot is the JSON built by ``tracking.anilist_api.fetch_snapshot``.
"""

import dataclasses
import json
from datetime import UTC, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.utils.translation import gettext as _

from media.anilist import fuzzy_date, media_fields
from media.models import AniListMediaType

from ...choices import AnimeMangaStatus, DataTransferFormat
from ...import_metadata import _safe_int
from ...import_records import AnimeMangaRecord, ParsedImport, add_import_warning

ANILIST_STATUS_MAP = {status.upper(): status for status in AnimeMangaStatus.values}


def _load_snapshot(content: bytes) -> dict:
    try:
        snapshot = json.loads(content.decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError(_('The AniList snapshot is not valid JSON.')) from exc
    if not (
        isinstance(snapshot, dict)
        and all(isinstance(snapshot.get(media_type), list) for media_type in AniListMediaType.values)
    ):
        raise TypeError(_('The AniList snapshot is missing its lists.'))
    return snapshot


def _score(value) -> int | None:
    """A 0-100 AniList score on the 1-10 scale; 0 means unrated."""
    try:
        points = Decimal(str(value or 0))
    except InvalidOperation:
        return None
    if points <= 0:
        return None
    return max(1, min(10, int((points / 10).quantize(Decimal(1), rounding=ROUND_HALF_UP))))


def _timestamp(value) -> datetime | None:
    timestamp = _safe_int(value)
    return datetime.fromtimestamp(timestamp, tz=UTC) if timestamp else None


def _record(entry: dict, media_type: str, anilist_id: int, status: str) -> AnimeMangaRecord:
    return AnimeMangaRecord(
        media_type=media_type,
        anilist_id=anilist_id,
        status=status,
        progress=max(_safe_int(entry.get('progress')) or 0, 0),
        progress_volumes=(
            max(_safe_int(entry.get('progressVolumes')) or 0, 0) if media_type == AniListMediaType.MANGA else None
        ),
        score=_score(entry.get('score')),
        started_on=fuzzy_date(entry.get('startedAt')),
        completed_on=fuzzy_date(entry.get('completedAt')),
        status_at=_timestamp(entry.get('updatedAt')),
        created_at=_timestamp(entry.get('createdAt')),
        origin=media_type,
    )


def _known_dates(record: AnimeMangaRecord) -> list[datetime]:
    days = [
        datetime.combine(day, time.min, tzinfo=UTC) for day in (record.started_on, record.completed_on) if day
    ]
    return [*days, *(moment for moment in (record.created_at, record.status_at) if moment)]


def _date_undated(records: list[AnimeMangaRecord]) -> tuple[AnimeMangaRecord, ...]:
    """Entries AniList has no date for are dated before all the others, so they sort as the least recent."""
    oldest = min((moment for record in records for moment in _known_dates(record)), default=None)
    before = oldest - timedelta(days=1) if oldest else None
    return tuple(
        record if _known_dates(record) else dataclasses.replace(record, created_at=before, updated_at=before)
        for record in records
    )


def parse_anilist_snapshot(content: bytes) -> ParsedImport:
    snapshot = _load_snapshot(content)
    records: list[AnimeMangaRecord] = []
    catalog: dict[int, dict] = {}
    warnings: list[dict] = []
    seen = 0
    invalid = 0
    for media_type in AniListMediaType.values:
        for index, entry in enumerate(snapshot[media_type], start=1):
            seen += 1
            entry = entry if isinstance(entry, dict) else {}
            anilist_id = _safe_int(entry.get('mediaId'))
            status = ANILIST_STATUS_MAP.get(str(entry.get('status') or ''))
            if not anilist_id or not status:
                invalid += 1
                add_import_warning(
                    warnings,
                    'invalid_item',
                    _('The AniList entry has no media ID or a status that cannot be imported.'),
                    {'kind': 'json_item', 'collection': media_type, 'index': index},
                )
                continue
            records.append(_record(entry, media_type, anilist_id, status))
            node = entry.get('media')
            if isinstance(node, dict) and node.get('id') == anilist_id:
                catalog[anilist_id] = media_fields(node)
    summary = {
        media_type: sum(1 for record in records if record.media_type == media_type)
        for media_type in AniListMediaType.values
    }
    return ParsedImport(
        records=_date_undated(records),
        # The snapshot holds both complete lists, so an empty one is meaningful.
        collections_present=frozenset(AniListMediaType.values),
        invalid_count=invalid,
        report={
            'format': DataTransferFormat.JSON,
            'records_seen': seen,
            'invalid_count': invalid,
            'summary': summary,
            'total_items': seen,
            'files': [
                {'file': media_type, 'status': 'processed', 'records_seen': len(snapshot[media_type]), 'error': ''}
                for media_type in AniListMediaType.values
            ],
            'warnings': warnings,
            'warnings_total': invalid,
            'warnings_truncated': invalid > len(warnings),
        },
        anilist_media=catalog,
    )


def analyze_anilist_snapshot(content: bytes) -> dict:
    parsed = parse_anilist_snapshot(content)
    return {
        **parsed.report,
        'records_imported': 0,
        'records_skipped': parsed.report['records_seen'],
        'metadata_hits': 0,
        'metadata_fetches': 0,
        'metadata_errors': 0,
    }
