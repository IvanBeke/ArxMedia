"""Anime and manga totals of a user's list."""

from media.anilist import show_adult
from media.models import AniListMediaType
from tracking.choices import AnimeMangaStatus
from tracking.models import AnimeMangaEntry


def _type_stats(rows: list[tuple]) -> dict:
    statuses = dict.fromkeys(AnimeMangaStatus.values, 0)
    distribution = dict.fromkeys(range(1, 11), 0)
    for status, _progress, _volumes, score, _duration in rows:
        statuses[status] += 1
        if score:
            distribution[score] += 1
    rated = sum(distribution.values())
    total_score = sum(score * count for score, count in distribution.items())
    return {
        'total': len(rows),
        'statuses': statuses,
        'average_score': round(total_score / rated, 2) if rated else None,
        'score_distribution': [{'score': score, 'count': count} for score, count in distribution.items()],
    }


def anime_manga_stats(user_id: int) -> dict:
    rows: dict[str, list[tuple]] = {media_type: [] for media_type in AniListMediaType.values}
    entries = AnimeMangaEntry.objects.filter(user_id=user_id)
    if not show_adult():
        entries = entries.exclude(media__is_adult=True)
    query = entries.values_list(
        'media__media_type', 'status', 'progress', 'progress_volumes', 'score', 'media__duration'
    )
    for media_type, *row in query:
        rows[media_type].append(tuple(row))
    anime, manga = rows[AniListMediaType.ANIME], rows[AniListMediaType.MANGA]
    return {
        'anime': {
            **_type_stats(anime),
            'episodes': sum(row[1] for row in anime),
            'minutes': sum(row[1] * (row[4] or 0) for row in anime),
        },
        'manga': {
            **_type_stats(manga),
            'chapters': sum(row[1] for row in manga),
            'volumes': sum(row[2] for row in manga),
        },
    }
