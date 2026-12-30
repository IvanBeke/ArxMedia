"""WeTrakr API snapshot import provider: pure parsing only (no DB/TMDB access).

The snapshot is the JSON built by ``tracking.wetrakr_api.fetch_snapshot``. It maps onto the same
records as the WeTrakr ZIP provider, so both sources share statuses, favorites and reports.
"""

import json
import math

from django.utils import timezone
from django.utils.translation import gettext as _

from ...choices import DataTransferFormat, MediaType, TvShowStatus, WatchEntryMediaType
from ...import_metadata import _parse_watched_at, _safe_int
from ...import_records import (
    LISTS_COLLECTION,
    RATINGS_COLLECTION,
    WATCH_HISTORY_COLLECTION,
    WATCHLIST_COLLECTION,
    ListItemRecord,
    ParsedImport,
    RatingRecord,
    StatusRecord,
    UnresolvedEpisodeRecord,
    WatchEntryRecord,
)
from ...wetrakr_api import FAVORITES, LISTS, RATINGS, TRACKING
from .wetrakr_common import (
    WETRAKR_FAVORITES_DESCRIPTION,
    WETRAKR_FAVORITES_LIST_NAME,
    WETRAKR_STATUS_MAP,
    WetrakrState,
    analysis_report,
    build_parsed_import,
    media_type_for,
    positive_int,
    reject_row,
)

MAX_LIST_NAME_LENGTH = 200


def _load_snapshot(content: bytes) -> dict:
    try:
        snapshot = json.loads(content.decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError(_('The WeTrakr API snapshot is not valid JSON.')) from exc
    if not (isinstance(snapshot, dict) and isinstance(snapshot.get('groups'), list)):
        raise TypeError(_('The WeTrakr API snapshot is missing its sync groups.'))
    return snapshot


def _rows(snapshot: dict, key: str) -> list[dict]:
    rows = snapshot.get(key)
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _timestamp(value):
    return _parse_watched_at(value) if isinstance(value, str) else None


def _tmdb_id(row: dict, key: str = 'ids') -> int | None:
    ids = row.get(key)
    return positive_int(ids.get('tmdb')) if isinstance(ids, dict) else None


def _reject(state: WetrakrState, section: str, index: int, code: str, message: str, column: str | None = None,
            counter: str | None = None) -> None:
    location = {'kind': 'api_row', 'section': section, 'row': index, 'column': column}
    reject_row(state, code, message, location, counter)


def _skip_removed(state: WetrakrState, row: dict) -> bool:
    """Rows WeTrakr marks as removed are never imported as active data."""
    if row.get('status') != 'removed':
        return False
    state.skip_breakdown['skipped_removed'] = state.skip_breakdown.get('skipped_removed', 0) + 1
    return True


def _supported_media_type(state: WetrakrState, row: dict, section: str, index: int) -> str:
    media_type = media_type_for(str(row.get('type') or '').strip().lower())
    if not media_type:
        state.unsupported_records += 1
        _reject(
            state, section, index, 'unsupported_media_type', _('The row uses an unsupported media type.'), 'type',
            'skipped_unsupported_media_type',
        )
    return media_type


def _record_missing_tmdb(state: WetrakrState, section: str, index: int) -> None:
    _reject(
        state, section, index, 'missing_tmdb_id', _('The row does not contain a valid TMDB ID.'), 'ids.tmdb',
        'skipped_missing_tmdb_id',
    )


def _note_wetrakr_id(state: WetrakrState, media_type: str, tmdb_id: int, value) -> None:
    wetrakr_id = positive_int(value)
    if wetrakr_id:
        state.wetrakr_ids[media_type][tmdb_id] = wetrakr_id


def _handle_play(state: WetrakrState, row: dict, index: int) -> None:
    watched_at = None if row.get('watched_at_unknown') is True else _timestamp(row.get('watched_at'))
    if row.get('target') == 'movies':
        tmdb_id = _tmdb_id(row)
        if not tmdb_id:
            _record_missing_tmdb(state, 'plays', index)
            return
        _note_wetrakr_id(state, MediaType.MOVIE, tmdb_id, row.get('id'))
        state.records.append(
            WatchEntryRecord(media_type=WatchEntryMediaType.MOVIE, tmdb_id=tmdb_id, watched_at=watched_at, origin='plays')
        )
        return
    _handle_episode_play(state, row, index, watched_at)


def _handle_episode_play(state: WetrakrState, row: dict, index: int, watched_at) -> None:
    season_number = _safe_int(row.get('season_number'))
    episode_number = positive_int(row.get('number'))
    if season_number is None or season_number < 0 or episode_number is None:
        _reject(
            state, 'plays', index, 'missing_episode_number',
            _('The watched episode is missing a valid season or episode number.'),
            'season_number' if season_number is None or season_number < 0 else 'number',
        )
        return
    show_id = _tmdb_id(row, 'show_ids')
    if show_id:
        state.show_ids_for_metadata.add(show_id)
        _note_wetrakr_id(state, MediaType.TV, show_id, row.get('show_id'))
        state.records.append(
            WatchEntryRecord(
                media_type=WatchEntryMediaType.EPISODE,
                tmdb_id=show_id,
                watched_at=watched_at,
                season_number=season_number,
                episode_number=episode_number,
                origin='plays',
            )
        )
        return
    episode_id = _tmdb_id(row)
    if not episode_id:
        _record_missing_tmdb(state, 'plays', index)
        return
    state.unresolved_episodes.append(
        UnresolvedEpisodeRecord(
            episode_tmdb_id=episode_id,
            season_number=season_number,
            episode_number=episode_number,
            watched_at=watched_at,
            origin='plays',
            row_number=index,
        )
    )


def _note_show(state: WetrakrState, media_type: str, tmdb_id: int) -> None:
    if media_type == MediaType.TV:
        state.show_ids_for_metadata.add(tmdb_id)


def _mapped_status(row: dict) -> str | None:
    list_name = str(row.get('list') or '').strip().lower()
    return TvShowStatus.WATCHED if list_name == 'watched' else WETRAKR_STATUS_MAP.get(list_name)


def _handle_status(state: WetrakrState, row: dict, index: int) -> None:
    media_type = _supported_media_type(state, row, 'statuses', index)
    if not media_type:
        return
    tmdb_id = _tmdb_id(row)
    if not tmdb_id:
        _record_missing_tmdb(state, 'statuses', index)
        return
    _note_show(state, media_type, tmdb_id)
    _note_wetrakr_id(state, media_type, tmdb_id, row.get('id'))
    status = _mapped_status(row)
    if not status:
        state.unsupported_records += 1
        _reject(
            state, 'statuses', index, 'unsupported_status',
            _('The tracking list cannot be mapped to an ArxMedia status.'), 'list', 'skipped_invalid_status',
        )
        return
    state.records.append(
        StatusRecord(
            media_type=media_type,
            tmdb_id=tmdb_id,
            status=status,
            status_at=_timestamp(row.get('tracked_at')) or _timestamp(row.get('last_watched_at')),
            origin='statuses',
        )
    )
    if status == TvShowStatus.PLAN_TO_WATCH:
        state.collections.add(WATCHLIST_COLLECTION)


def _rounded_score(value) -> int | None:
    try:
        score = math.floor(float(value) + 0.5)
    except (TypeError, ValueError):
        return None
    return score if 1 <= score <= 10 else None


def _handle_rating(state: WetrakrState, row: dict, index: int) -> None:
    if _skip_removed(state, row):
        return
    media_type = _supported_media_type(state, row, 'ratings', index)
    if not media_type:
        return
    tmdb_id = _tmdb_id(row)
    if not tmdb_id:
        _record_missing_tmdb(state, 'ratings', index)
        return
    score = _rounded_score(row.get('rating'))
    rated_at = _timestamp(row.get('rated_at'))
    if score is None or rated_at is None:
        _reject(
            state, 'ratings', index, 'invalid_rating',
            _('The rating must be from 1 to 10 (0 means unrated) with a valid rated_at.'),
            'rating' if score is None else 'rated_at', 'skipped_invalid_rating',
        )
        return
    _note_show(state, media_type, tmdb_id)
    _note_wetrakr_id(state, media_type, tmdb_id, row.get('id'))
    state.records.append(
        RatingRecord(media_type=media_type, tmdb_id=tmdb_id, score=score, rated_at=rated_at, origin='ratings')
    )


def _list_entry(state: WetrakrState, name: str, description: str) -> dict:
    return state.lists_by_name.setdefault(
        name.casefold(), {'name': name, 'description': description, 'items': [], 'seen': set()}
    )


def _add_list_item(state: WetrakrState, section: str, index: int, entry: dict, row: dict, *, rank: int, added_at) -> None:
    media_type = _supported_media_type(state, row, section, index)
    if not media_type:
        return
    tmdb_id = _tmdb_id(row)
    if not tmdb_id:
        _record_missing_tmdb(state, section, index)
        return
    item_key = (media_type, tmdb_id)
    if item_key in entry['seen']:
        _reject(state, section, index, 'duplicate_list_item', _('The WeTrakr list contains a duplicate item.'), 'ids.tmdb')
        return
    entry['seen'].add(item_key)
    entry['items'].append(
        ListItemRecord(media_type=media_type, tmdb_id=tmdb_id, added_at=added_at or timezone.now(), custom_order=rank - 1)
    )


def _handle_favorite(state: WetrakrState, row: dict, index: int) -> None:
    """A favorite's rank is its position, so favorites are always read whole."""
    if _skip_removed(state, row):
        return
    entry = _list_entry(state, WETRAKR_FAVORITES_LIST_NAME, WETRAKR_FAVORITES_DESCRIPTION)
    added_at = _timestamp(row.get('favorited_at')) or _timestamp(row.get('created_at')) or _timestamp(row.get('updated_at'))
    _add_list_item(state, 'favorites', index, entry, row, rank=index, added_at=added_at)


def _handle_list(state: WetrakrState, list_row: dict, index: int) -> None:
    if _skip_removed(state, list_row):
        return
    name = str(list_row.get('name') or '').strip()
    if not name or len(name) > MAX_LIST_NAME_LENGTH:
        _reject(
            state, 'lists', index, 'invalid_list_name',
            _('The list name is missing or longer than 200 characters.'), 'name',
        )
        return
    if list_row.get('locked'):
        state.preserved_list_names.add(name.casefold())
        _reject(
            state, 'lists', index, 'locked_list',
            _('The WeTrakr list "%(name)s" is locked by the owner plan and was not imported.') % {'name': name}, 'locked',
        )
        return
    entry = _list_entry(state, name, str(list_row.get('description') or '').strip())
    for item_index, item in enumerate(_rows(list_row, 'items'), start=1):
        state.records_seen += 1
        rank = positive_int(item.get('list_item_rank')) or item_index
        _add_list_item(
            state, 'lists', item_index, entry, item, rank=rank, added_at=_timestamp(item.get('list_item_created_at'))
        )


def _section_report(section: str, count: int) -> dict:
    return {'file': section, 'status': 'processed', 'records_seen': count, 'error': ''}


def _process_tracking(state: WetrakrState, snapshot: dict) -> None:
    _process_section(state, 'plays', _rows(snapshot, 'plays'), _handle_play, WATCH_HISTORY_COLLECTION)
    _process_section(state, 'statuses', _rows(snapshot, 'statuses'), _handle_status)


def _process_ratings(state: WetrakrState, snapshot: dict) -> None:
    _process_section(state, 'ratings', _rows(snapshot, 'ratings'), _handle_rating, RATINGS_COLLECTION)


def _process_favorites(state: WetrakrState, snapshot: dict) -> None:
    _process_section(state, 'favorites', _rows(snapshot, 'favorites'), _handle_favorite, LISTS_COLLECTION)


def _process_lists(state: WetrakrState, snapshot: dict) -> None:
    rows = _rows(snapshot, 'lists')
    before = state.records_seen
    for index, list_row in enumerate(rows, start=1):
        _handle_list(state, list_row, index)
    state.files_processed += 1
    state.files_report.append(_section_report('lists', state.records_seen - before))
    if rows:
        state.collections.add(LISTS_COLLECTION)


_GROUP_PROCESSORS = {
    TRACKING: _process_tracking,
    RATINGS: _process_ratings,
    FAVORITES: _process_favorites,
    LISTS: _process_lists,
}


def _process_snapshot(state: WetrakrState, snapshot: dict) -> None:
    for group in snapshot['groups']:
        processor = _GROUP_PROCESSORS.get(group)
        if processor:
            processor(state, snapshot)


def _process_section(state: WetrakrState, section: str, rows: list[dict], handler, collection: str | None = None) -> None:
    state.files_processed += 1
    state.records_seen += len(rows)
    state.files_report.append(_section_report(section, len(rows)))
    if rows and collection:
        state.collections.add(collection)
    for index, row in enumerate(rows, start=1):
        handler(state, row, index)


def parse_wetrakr_api_snapshot(content: bytes) -> ParsedImport:
    state = WetrakrState()
    _process_snapshot(state, _load_snapshot(content))
    return build_parsed_import(state, DataTransferFormat.JSON)


def analyze_wetrakr_api_snapshot(content: bytes) -> dict:
    return analysis_report(parse_wetrakr_api_snapshot(content))
