"""State and helpers shared by the WeTrakr ZIP and API import providers."""

from ...choices import DataTransferFormat, ListPrivacy, MediaType, TvShowStatus
from ...import_metadata import _safe_int
from ...import_records import (
    ListRecord,
    ParsedImport,
    RatingRecord,
    StatusRecord,
    UnresolvedEpisodeRecord,
    WatchEntryRecord,
    add_import_warning,
)

WETRAKR_FAVORITES_LIST_NAME = 'Favorites (WeTrakr)'
WETRAKR_FAVORITES_DESCRIPTION = 'Imported from WeTrakr.'
WETRAKR_STATUS_MAP = {
    'watching': TvShowStatus.WATCHING,
    'waiting': TvShowStatus.WATCHING,
    'paused': TvShowStatus.WATCHING,
    'hold': TvShowStatus.WATCHING,
    'plantowatch': TvShowStatus.PLAN_TO_WATCH,
    'planning': TvShowStatus.PLAN_TO_WATCH,
    'discarded': TvShowStatus.DROPPED,
    'dropped': TvShowStatus.DROPPED,
}


class WetrakrState:
    """Mutable state threaded through the row handling."""

    def __init__(self) -> None:
        self.records: list[WatchEntryRecord | StatusRecord | RatingRecord] = []
        self.unresolved_episodes: list[UnresolvedEpisodeRecord] = []
        self.show_ids_for_metadata: set[int] = set()
        self.wetrakr_ids: dict[str, dict[int, int]] = {MediaType.MOVIE: {}, MediaType.TV: {}}
        self.lists_by_name: dict[str, dict] = {}
        self.preserved_list_names: set[str] = set()
        self.collections: set[str] = set()
        self.warnings: list[dict] = []
        self.files_report: list[dict] = []
        self.invalid_count = 0
        self.files_processed = 0
        self.files_failed = 0
        self.unsupported_files = 0
        self.unsupported_records = 0
        self.records_seen = 0
        self.skip_breakdown: dict[str, int] = {
            'skipped_missing_tmdb_id': 0,
            'skipped_unsupported_media_type': 0,
            'skipped_invalid_status': 0,
            'skipped_invalid_rating': 0,
        }


def positive_int(value) -> int | None:
    parsed = _safe_int(value)
    return parsed if parsed is not None and parsed > 0 else None


def media_type_for(value: str) -> str:
    return {
        'movie': MediaType.MOVIE,
        'show': MediaType.TV,
    }.get(value, '')


def reject_row(state: WetrakrState, code: str, message: str, location: dict, counter: str | None = None) -> None:
    state.invalid_count += 1
    if counter:
        state.skip_breakdown[counter] = state.skip_breakdown.get(counter, 0) + 1
    add_import_warning(state.warnings, code, message, location)


def _summary(records: list, list_count: int, unresolved_count: int) -> dict:
    counts = {'watch_history': unresolved_count, 'watchlist': 0, 'ratings': 0, 'lists': list_count}
    for record in records:
        if isinstance(record, WatchEntryRecord):
            counts['watch_history'] += 1
        elif isinstance(record, StatusRecord) and record.status == TvShowStatus.PLAN_TO_WATCH:
            counts['watchlist'] += 1
        elif isinstance(record, RatingRecord):
            counts['ratings'] += 1
    return counts


def _list_items_by_media(parsed_lists: list, media_type: str) -> frozenset:
    return frozenset(
        item.tmdb_id for record in parsed_lists for item in record.items if item.media_type == media_type
    )


def _report(state: WetrakrState, parsed_lists: list, data_format: str) -> dict:
    records_seen = state.records_seen
    return {
        'format': data_format,
        'files_processed': state.files_processed,
        'files_failed': state.files_failed,
        'unsupported_files': state.unsupported_files,
        'unsupported_records': state.unsupported_records,
        'records_seen': records_seen,
        'invalid_count': state.invalid_count,
        'summary': _summary(state.records, len(parsed_lists), len(state.unresolved_episodes)),
        'total_items': records_seen,
        'media_records_seen': len(state.records) + len(state.unresolved_episodes),
        'list_items_seen': sum(len(record.items) for record in parsed_lists),
        'unresolved_episode_records': len(state.unresolved_episodes),
        **state.skip_breakdown,
        'files': state.files_report,
        'warnings': state.warnings,
        'warnings_total': state.invalid_count,
        'warnings_truncated': state.invalid_count > len(state.warnings),
    }


def build_parsed_import(state: WetrakrState, data_format: str = DataTransferFormat.ZIP) -> ParsedImport:
    parsed_lists = [
        ListRecord(
            name=record['name'],
            description=record['description'],
            privacy=ListPrivacy.PRIVATE,
            items=tuple(record['items']),
        )
        for record in state.lists_by_name.values()
    ]
    return ParsedImport(
        records=tuple(state.records),
        collections_present=frozenset(state.collections),
        invalid_count=state.invalid_count,
        report=_report(state, parsed_lists, data_format),
        prefetch_only_ids={
            MediaType.MOVIE: _list_items_by_media(parsed_lists, MediaType.MOVIE),
            MediaType.TV: _list_items_by_media(parsed_lists, MediaType.TV),
        },
        lists=tuple(parsed_lists),
        unresolved_episodes=tuple(state.unresolved_episodes),
        show_ids_for_metadata=frozenset(state.show_ids_for_metadata),
        preserved_list_names=frozenset(state.preserved_list_names),
        wetrakr_ids=state.wetrakr_ids,
    )


def analysis_report(parsed: ParsedImport) -> dict:
    report = dict(parsed.report)
    report.update(
        {
            'records_imported': 0,
            'records_skipped': parsed.report['records_seen'],
            'metadata_hits': 0,
            'metadata_fetches': 0,
            'metadata_errors': 0,
        }
    )
    return report
