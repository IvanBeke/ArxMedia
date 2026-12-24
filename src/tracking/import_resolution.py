"""Resolve source episode and MAL IDs before applying tracking records."""

import dataclasses
from collections import defaultdict

from django.utils.translation import gettext as _

from media.models import AniListMedia, Episode

from .choices import WatchEntryMediaType
from .import_records import (
    WATCH_HISTORY_COLLECTION,
    ParsedImport,
    WatchEntryRecord,
    add_import_warning,
)


def mal_id_map(keys: set[tuple[str, int]]) -> dict[tuple[str, int], frozenset[int]]:
    """(media type, MAL id) to the AniList ids stored locally for it."""
    if not keys:
        return {}
    matches: dict[tuple[str, int], set[int]] = defaultdict(set)
    rows = AniListMedia.objects.filter(mal_id__in={mal_id for _media_type, mal_id in keys}).values_list(
        'media_type', 'mal_id', 'anilist_id'
    )
    for media_type, mal_id, anilist_id in rows.iterator():
        if mal_id:
            matches[(media_type, mal_id)].add(anilist_id)
    return {key: frozenset(matches[key]) for key in keys if key in matches}


def episode_parent_map(episode_ids: set[int]) -> dict[int, frozenset[int]]:
    """Return exact episode-ID to parent-show mappings from the local catalog."""
    if not episode_ids:
        return {}
    parents: dict[int, set[int]] = defaultdict(set)
    rows = Episode.objects.filter(tmdb_id__in=episode_ids).values_list(
        'tmdb_id', 'season__show__tmdb_id'
    )
    for episode_id, show_id in rows.iterator():
        if episode_id and show_id:
            parents[int(episode_id)].add(int(show_id))
    return {episode_id: frozenset(show_ids) for episode_id, show_ids in parents.items()}


def candidate_show_ids(parsed: ParsedImport) -> tuple[int, ...]:
    """Return source-provided show IDs to synchronize before ID resolution."""
    return tuple(sorted(parsed.show_ids_for_metadata))


def resolve_episode_records(parsed: ParsedImport, parent_map: dict[int, frozenset[int]]) -> ParsedImport:
    """Replace unresolved episode records with exact parent-show watch records."""
    if not parsed.unresolved_episodes:
        return parsed

    warnings = list(parsed.report.get('warnings') or [])
    records = list(parsed.records)
    invalid_count, resolved_count, unresolved_count = parsed.invalid_count, 0, 0

    for episode in parsed.unresolved_episodes:
        location = {
            'kind': 'csv_row',
            'file': episode.origin,
            'row': episode.row_number,
            'column': 'tmdb_id',
        }
        if _resolve_single_parent(records, episode, parent_map):
            resolved_count += 1
            continue
        unresolved_count += 1
        _warn_unresolved_parent(warnings, episode, parent_map, location)
    invalid_count += unresolved_count
    return _resolved_parsed(parsed, records, warnings, invalid_count, resolved_count, unresolved_count)


def _resolve_single_parent(records, episode, parent_map: dict[int, frozenset[int]]) -> bool:
    parent_ids = parent_map.get(episode.episode_tmdb_id, frozenset())
    if len(parent_ids) != 1:
        return False
    records.append(
        WatchEntryRecord(
            media_type=WatchEntryMediaType.EPISODE,
            tmdb_id=next(iter(parent_ids)),
            watched_at=episode.watched_at,
            season_number=episode.season_number,
            episode_number=episode.episode_number,
            origin=episode.origin,
        )
    )
    return True


def _warn_unresolved_parent(warnings, episode, parent_map, location):
    parent_ids = parent_map.get(episode.episode_tmdb_id, frozenset())
    if len(parent_ids) > 1:
        add_import_warning(
            warnings,
            'ambiguous_episode_parent',
            _('The episode ID maps to more than one local parent show and was skipped.'),
            location,
        )
    else:
        add_import_warning(
            warnings,
            'unresolved_episode',
            _('The episode ID could not be matched to a local parent show and was skipped.'),
            location,
        )


def _resolved_parsed(parsed, records, warnings, invalid_count, resolved_count, unresolved_count) -> ParsedImport:
    report = dict(parsed.report)
    summary = dict(report.get('summary') or {})
    summary['watch_history'] = sum(
        1 for record in records if isinstance(record, WatchEntryRecord)
    )
    report['summary'] = summary
    report['invalid_count'] = invalid_count
    report['warnings'] = warnings
    report['warnings_total'] = invalid_count
    report['warnings_truncated'] = invalid_count > len(warnings)
    report['media_records_seen'] = len(records)
    report['resolved_episode_records'] = resolved_count
    report['unresolved_episode_records'] = unresolved_count

    return dataclasses.replace(
        parsed,
        records=tuple(records),
        collections_present=_resolved_collections(records, parsed),
        invalid_count=invalid_count,
        report=report,
        unresolved_episodes=(),
    )


def resolve_mal_records(parsed: ParsedImport, mal_map: dict[tuple[str, int], frozenset[int]]) -> ParsedImport:
    """Give MAL-only records their AniList id; records without exactly one match are skipped with a warning."""
    records = list(parsed.records)
    report = dict(parsed.report)
    warnings = list(report.get('warnings') or [])
    skipped = {'unresolved_mal_id': 0, 'ambiguous_mal_id': 0}
    for record in parsed.unresolved_mal:
        matches = mal_map.get((record.media_type, record.mal_id or 0), frozenset())
        if len(matches) == 1:
            records.append(dataclasses.replace(record, anilist_id=next(iter(matches))))
            continue
        code = 'ambiguous_mal_id' if matches else 'unresolved_mal_id'
        message = (
            _('The MyAnimeList ID maps to more than one AniList title and was skipped.')
            if matches
            else _('The MyAnimeList ID could not be matched to an AniList title and was skipped.')
        )
        skipped[code] += 1
        add_import_warning(warnings, code, message, {'kind': 'mal_id', 'file': record.origin, 'mal_id': record.mal_id})
    invalid_count = parsed.invalid_count + sum(skipped.values())
    report.update(
        skipped,
        invalid_count=invalid_count,
        warnings=warnings,
        warnings_total=invalid_count,
        warnings_truncated=invalid_count > len(warnings),
    )
    return dataclasses.replace(
        parsed,
        records=tuple(records),
        invalid_count=invalid_count,
        report=report,
        unresolved_mal=(),
    )


def _resolved_collections(records, parsed) -> frozenset:
    collections = set(parsed.collections_present)
    if not any(isinstance(record, WatchEntryRecord) for record in records):
        collections.discard(WATCH_HISTORY_COLLECTION)
    return frozenset(collections)
