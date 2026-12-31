"""Anime and manga totals of a user's list."""

from media.anilist import show_adult
from media.models import AniListMediaType
from tracking.choices import AnimeMangaStatus
from tracking.models import AnimeMangaEntry


def visible_entries(user_id: int):
    """The user's anime and manga entries, without adult titles unless the site shows them."""
    entries = AnimeMangaEntry.objects.filter(user_id=user_id)
    return entries if show_adult() else entries.exclude(media__is_adult=True)


def _type_stats(rows: list[tuple]) -> dict:
    statuses = dict.fromkeys(AnimeMangaStatus.values, 0)
    for status, _progress, _volumes in rows:
        statuses[status] += 1
    return {'total': len(rows), 'statuses': statuses}


def anime_manga_stats(user_id: int) -> dict:
    rows: dict[str, list[tuple]] = {media_type: [] for media_type in AniListMediaType.values}
    query = visible_entries(user_id).values_list('media__media_type', 'status', 'progress', 'progress_volumes')
    for media_type, *row in query:
        rows[media_type].append(tuple(row))
    anime, manga = rows[AniListMediaType.ANIME], rows[AniListMediaType.MANGA]
    return {
        'anime': _type_stats(anime),
        'manga': {
            **_type_stats(manga),
            'chapters': sum(row[1] for row in manga),
            'volumes': sum(row[2] for row in manga),
        },
    }
