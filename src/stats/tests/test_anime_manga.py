import pytest
from django.utils import timezone

from media.models import AniListMedia
from stats.anime_manga import anime_manga_stats
from tracking.models import AnimeMangaEntry

pytestmark = pytest.mark.django_db


def _entry(user, anilist_id, media_type, **fields):
    media = AniListMedia.objects.create(
        anilist_id=anilist_id, media_type=media_type, duration=24, synced_at=timezone.now()
    )
    AnimeMangaEntry.objects.create(user=user, media=media, **fields)


def test_totals_per_type_in_one_query(auth_client, user, django_assert_num_queries):
    _entry(user, 1, 'anime', status='completed', progress=12, score=8)
    _entry(user, 2, 'anime', status='current', progress=3, score=5)
    _entry(user, 3, 'manga', status='current', progress=40, progress_volumes=4)

    with django_assert_num_queries(1):
        stats = anime_manga_stats(user.id)

    assert stats['anime']['episodes'] == 15
    assert stats['anime']['minutes'] == 360
    assert stats['anime']['average_score'] == 6.5
    assert stats['anime']['statuses']['completed'] == 1
    assert (stats['manga']['chapters'], stats['manga']['volumes']) == (40, 4)
    assert stats['manga']['average_score'] is None
    assert auth_client.get(f'/api/stats/{user.username}/anime-manga/').status_code == 200
