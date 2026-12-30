"""Canonical normalized import records.

Providers parse source files into these pure data structures; the import
engine is the single writer that turns them into database rows. Records carry
an ``origin`` label (file name or section) used only for reporting.
"""

import dataclasses
from datetime import date, datetime

from .choices import MediaType, WatchEntryMediaType

IMPORT_WARNING_LIMIT = 500


def add_import_warning(warnings: list[dict], code: str, message: str, location: dict):
    if len(warnings) < IMPORT_WARNING_LIMIT:
        warnings.append({'code': code, 'message': message, 'location': location})
        return
    return

WATCH_HISTORY_COLLECTION = 'watch_history'
WATCHLIST_COLLECTION = 'watchlist'
RATINGS_COLLECTION = 'ratings'
DROPPED_COLLECTION = 'dropped'
LISTS_COLLECTION = 'lists'
ANIME_COLLECTION = 'anime'
MANGA_COLLECTION = 'manga'


def _dt_key(value: datetime | None) -> str:
    return value.isoformat() if value else ''


@dataclasses.dataclass(frozen=True)
class WatchEntryRecord:
    media_type: str  # WatchEntryMediaType: movie | episode
    tmdb_id: int
    watched_at: datetime | None = None
    season_number: int | None = None
    episode_number: int | None = None
    origin: str = ''

    @property
    def item_key(self) -> tuple[str, str, int]:
        return ('watch_entry', self.media_type, self.tmdb_id)

    def mirror_key(self) -> tuple:
        return (self.media_type, self.tmdb_id, self.season_number, self.episode_number)

    def sort_key(self) -> tuple:
        return (
            0,
            self.media_type,
            self.tmdb_id,
            self.season_number if self.season_number is not None else -1,
            self.episode_number if self.episode_number is not None else -1,
            _dt_key(self.watched_at),
        )


@dataclasses.dataclass(frozen=True)
class UnresolvedEpisodeRecord:
    """A WeTrakr episode row whose parent show still needs ID resolution."""

    episode_tmdb_id: int
    season_number: int
    episode_number: int
    watched_at: datetime | None = None
    origin: str = ''
    row_number: int | None = None


@dataclasses.dataclass(frozen=True)
class StatusRecord:
    media_type: str  # MediaType: movie | tv
    tmdb_id: int
    status: str  # TvShowStatus
    status_at: datetime | None = None
    progress: int | None = None  # TV watched-episodes hint from the source
    origin: str = ''

    def __post_init__(self):
        if self.media_type not in (MediaType.MOVIE, MediaType.TV):
            raise ValueError('StatusRecord.media_type must be movie or tv')

    @property
    def item_key(self) -> tuple[str, str, int]:
        return ('status', self.media_type, self.tmdb_id)

    def sort_key(self) -> tuple:
        return (1, self.media_type, self.tmdb_id, _dt_key(self.status_at), self.progress or 0)


@dataclasses.dataclass(frozen=True)
class RatingRecord:
    media_type: str  # MediaType: movie | tv
    tmdb_id: int
    score: int
    rated_at: datetime | None = None
    origin: str = ''

    @property
    def item_key(self) -> tuple[str, str, int]:
        return ('rating', self.media_type, self.tmdb_id)

    def sort_key(self) -> tuple:
        return (2, self.media_type, self.tmdb_id, self.score)


@dataclasses.dataclass(frozen=True)
class ListItemRecord:
    media_type: str
    tmdb_id: int
    added_at: datetime
    custom_order: int = 0


@dataclasses.dataclass(frozen=True)
class ListRecord:
    name: str
    description: str = ''
    privacy: str = 'public'
    items: tuple[ListItemRecord, ...] = ()


@dataclasses.dataclass(frozen=True)
class AnimeMangaRecord:
    media_type: str  # AniListMediaType: anime | manga
    anilist_id: int | None  # None while only the MAL id is known
    status: str  # AnimeMangaStatus
    mal_id: int | None = None
    progress: int = 0
    progress_volumes: int | None = None  # None when the source does not track volumes
    score: int | None = None
    started_on: date | None = None
    completed_on: date | None = None
    status_at: datetime | None = None
    created_at: datetime | None = None
    origin: str = ''

    def sort_key(self) -> tuple:
        return (3, self.media_type, self.anilist_id or 0, _dt_key(self.status_at), self.progress)


ImportRecord = WatchEntryRecord | StatusRecord | RatingRecord | AnimeMangaRecord


@dataclasses.dataclass(frozen=True)
class ParsedImport:
    """Deterministic result of parsing an import file."""

    records: tuple[ImportRecord, ...]
    collections_present: frozenset[str]
    invalid_count: int
    report: dict  # Provider-specific static report (seen counts, warnings, files[], skipped_* breakdowns, total_items).
    prefetch_only_ids: dict[str, frozenset[int]] = dataclasses.field(default_factory=dict)  # ids needing metadata but producing no record
    lists: tuple[ListRecord, ...] = ()
    unresolved_episodes: tuple[UnresolvedEpisodeRecord, ...] = ()
    show_ids_for_metadata: frozenset[int] = dataclasses.field(default_factory=frozenset)
    preserved_list_names: frozenset[str] = frozenset()  # casefolded; present at the source but unreadable, so mirroring keeps them
    anilist_media: dict[int, dict] = dataclasses.field(default_factory=dict)  # catalog data supplied by the source
    unresolved_mal: tuple[AnimeMangaRecord, ...] = ()
    wetrakr_ids: dict[str, dict[int, int]] = dataclasses.field(default_factory=dict)  # media type -> {tmdb_id: WeTrakr id}

    def sorted_records(self) -> tuple[ImportRecord, ...]:
        return tuple(sorted(self.records, key=lambda record: record.sort_key()))

    def watch_entries(self) -> tuple[WatchEntryRecord, ...]:
        return tuple(record for record in self.records if isinstance(record, WatchEntryRecord))

    def statuses(self) -> tuple[StatusRecord, ...]:
        return tuple(record for record in self.records if isinstance(record, StatusRecord))

    def ratings(self) -> tuple[RatingRecord, ...]:
        return tuple(record for record in self.records if isinstance(record, RatingRecord))

    def anime_manga(self) -> tuple[AnimeMangaRecord, ...]:
        return tuple(record for record in self.records if isinstance(record, AnimeMangaRecord))

    def unique_media_ids(self) -> dict[str, set[int]]:
        ids: dict[str, set[int]] = {
            MediaType.MOVIE: set(self.prefetch_only_ids.get(MediaType.MOVIE, ())),
            MediaType.TV: set(self.prefetch_only_ids.get(MediaType.TV, ())),
        }
        for record in self.records:
            media_type: str
            if isinstance(record, AnimeMangaRecord):
                continue
            if isinstance(record, WatchEntryRecord):
                media_type = MediaType.TV if record.media_type == WatchEntryMediaType.EPISODE else MediaType.MOVIE
            else:
                media_type = record.media_type
            if media_type in ids:
                ids[media_type].add(record.tmdb_id)
        return ids

    def touched_item_keys(self) -> set[tuple[str, str, int]]:
        keys = set()
        for record in self.records:
            if isinstance(record, AnimeMangaRecord):
                continue
            kind, media_type, tmdb_id = record.item_key
            media = MediaType.TV if (kind, media_type) == ('watch_entry', 'episode') else media_type
            keys.add((kind, media, tmdb_id))
        for media_type, ids in self.prefetch_only_ids.items():
            for tmdb_id in ids:
                keys.add(('prefetch', media_type, tmdb_id))
        return keys
