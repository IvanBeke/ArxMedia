from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from media.models import Episode, Season, TVShow
from tracking.models import (
    UserMediaStatus,
    WatchEntry,
)
from tracking.status_sync import refresh_show_status

User = get_user_model()


pytestmark = pytest.mark.django_db

class EpisodeTests:
    def test_mark_episode_watched(self, user, auth_client, user2, tmdb_noop):
        data = {'tmdb_id': 123, 'season_number': 1, 'episode_number': 1}
        response = auth_client.post('/api/tracking/episodes/mark/', data)
        assert response.status_code == 201

    @pytest.mark.parametrize(('show_status', 'expected'), [('Ended', True), ('Returning Series', False)])
    def test_mark_last_episode_reports_show_completed(self, user, auth_client, tmdb_noop, show_status, expected):
        show = TVShow.objects.create(tmdb_id=9300, name='Finale Show', status=show_status)
        season = Season.objects.create(show=show, tmdb_id=93001, season_number=1, name='Season 1')
        Episode.objects.create(season=season, tmdb_id=930011, episode_number=1, name='Ep 1', air_date='2024-01-01')
        Episode.objects.create(season=season, tmdb_id=930012, episode_number=2, name='Ep 2', air_date='2024-01-02')

        first = auth_client.post('/api/tracking/episodes/mark/', {'tmdb_id': 9300, 'season_number': 1, 'episode_number': 1})
        last = auth_client.post('/api/tracking/episodes/mark/', {'tmdb_id': 9300, 'season_number': 1, 'episode_number': 2})
        repeat = auth_client.post('/api/tracking/episodes/mark/', {'tmdb_id': 9300, 'season_number': 1, 'episode_number': 2})

        assert first.data['show_completed'] is False
        assert last.data['show_completed'] is expected
        assert repeat.data['show_completed'] is False

    def test_unmark_episode_watched(self, user, auth_client, user2, tmdb_noop):
        WatchEntry.objects.create(
            user=user, media_type='episode', tmdb_id=123,
            season_number=1, episode_number=1
        )
        data = {'tmdb_id': 123, 'season_number': 1, 'episode_number': 1}
        response = auth_client.post('/api/tracking/episodes/unmark/', data)
        assert response.status_code == 200

    def test_mark_episode_watched_allows_season_zero(self, user, auth_client, user2, tmdb_noop):
        response = auth_client.post('/api/tracking/episodes/mark/', {
            'tmdb_id': 124,
            'season_number': 0,
            'episode_number': 1,
        })

        assert response.status_code == 201
        assert WatchEntry.objects.filter(
                user=user,
                media_type='episode',
                tmdb_id=124,
                season_number=0,
                episode_number=1,
            ).exists()

    def test_unmark_episode_watched_allows_season_zero(self, user, auth_client, user2, tmdb_noop):
        WatchEntry.objects.create(
            user=user,
            media_type='episode',
            tmdb_id=124,
            season_number=0,
            episode_number=1,
        )

        response = auth_client.post('/api/tracking/episodes/unmark/', {
            'tmdb_id': 124,
            'season_number': 0,
            'episode_number': 1,
        })

        assert response.status_code == 200
        assert response.data['deleted']

    def test_get_watched_episodes(self, user, auth_client, user2, tmdb_noop):
        WatchEntry.objects.create(
            user=user, media_type='episode', tmdb_id=123,
            season_number=1, episode_number=1
        )
        response = auth_client.get('/api/tracking/episodes/watched/?tmdb_id=123')
        assert response.status_code == 200
        assert len(response.data['episodes']) == 1


class SeasonTests:
    def test_mark_season_watched(self, user, auth_client, user2, tmdb_noop):
        data = {'tmdb_id': 123, 'season_number': 1}
        response = auth_client.post('/api/tracking/seasons/mark/', data)
        assert response.status_code == 404

    def test_unmark_season_watched(self, user, auth_client, user2, tmdb_noop):
        data = {'tmdb_id': 123, 'season_number': 1}
        response = auth_client.post('/api/tracking/seasons/unmark/', data)
        assert response.status_code == 200

    def test_mark_season_watched_returns_episode_records(self, user, auth_client, user2, tmdb_noop):
        show = TVShow.objects.create(tmdb_id=124, name='Season Show')
        season = Season.objects.create(show=show, tmdb_id=1241, season_number=1, name='Season 1')
        Episode.objects.create(season=season, tmdb_id=12411, episode_number=1, name='Episode 1', air_date=date(2020, 1, 1))
        Episode.objects.create(season=season, tmdb_id=12412, episode_number=3, name='Episode 3', air_date=date(2020, 1, 1))

        response = auth_client.post('/api/tracking/seasons/mark/', {
            'tmdb_id': show.tmdb_id,
            'season_number': season.season_number,
        })

        assert response.status_code == 200
        assert response.data['marked'] == 2
        assert {(episode['season_number'], episode['episode_number']) for episode in response.data['episodes']} == {(1, 1), (1, 3)}
        assert all(episode['watched_at'] for episode in response.data['episodes'])

    def test_mark_season_watched_twice_does_not_duplicate_entries(self, user, auth_client, user2, tmdb_noop):
        show = TVShow.objects.create(tmdb_id=125, name='Twice Show')
        season = Season.objects.create(show=show, tmdb_id=1251, season_number=1, name='Season 1')
        Episode.objects.create(season=season, tmdb_id=12511, episode_number=1, name='Episode 1', air_date=date(2020, 1, 1))
        Episode.objects.create(season=season, tmdb_id=12512, episode_number=2, name='Episode 2', air_date=date(2020, 1, 1))

        for _ in range(2):
            response = auth_client.post('/api/tracking/seasons/mark/', {'tmdb_id': 125, 'season_number': 1})
            assert response.status_code == 200

        assert WatchEntry.objects.filter(user=user, media_type='episode', tmdb_id=125).count() == 2

    def test_mark_season_zero_watched(self, user, auth_client, user2, tmdb_noop):
        show = TVShow.objects.create(tmdb_id=126, name='Specials Show')
        season = Season.objects.create(show=show, tmdb_id=1260, season_number=0, name='Specials')
        Episode.objects.create(season=season, tmdb_id=12601, episode_number=1, name='Special 1', air_date=date(2020, 1, 1))

        response = auth_client.post('/api/tracking/seasons/mark/', {
            'tmdb_id': show.tmdb_id,
            'season_number': season.season_number,
        })

        assert response.status_code == 200
        assert response.data['marked'] == 1
        assert WatchEntry.objects.filter(
                user=user,
                media_type='episode',
                tmdb_id=show.tmdb_id,
                season_number=0,
                episode_number=1,
            ).exists()

    def test_unmark_season_watched_returns_deleted_episode_records(self, user, auth_client, user2, tmdb_noop):
        WatchEntry.objects.create(
            user=user,
            media_type='episode',
            tmdb_id=125,
            season_number=2,
            episode_number=4,
            watched_at=timezone.make_aware(timezone.datetime(2026, 1, 1, 10, 0, 0)),
        )
        WatchEntry.objects.create(
            user=user,
            media_type='episode',
            tmdb_id=125,
            season_number=2,
            episode_number=7,
            watched_at=timezone.make_aware(timezone.datetime(2026, 1, 2, 10, 0, 0)),
        )

        response = auth_client.post('/api/tracking/seasons/unmark/', {
            'tmdb_id': 125,
            'season_number': 2,
        })

        assert response.status_code == 200
        assert response.data['unmarked'] == 2
        assert {(episode['season_number'], episode['episode_number']) for episode in response.data['episodes']} == {(2, 4), (2, 7)}

    def test_unmark_show_watched(self, user, user2, auth_client, tmdb_noop):
        WatchEntry.objects.create(
            user=user, media_type='episode', tmdb_id=123,
            season_number=1, episode_number=1
        )
        WatchEntry.objects.create(
            user=user, media_type='episode', tmdb_id=123,
            season_number=1, episode_number=2
        )
        WatchEntry.objects.create(
            user=user, media_type='episode', tmdb_id=456,
            season_number=1, episode_number=1
        )
        WatchEntry.objects.create(
            user=user2, media_type='episode', tmdb_id=123,
            season_number=1, episode_number=1
        )

        response = auth_client.post('/api/tracking/shows/unmark/', {'tmdb_id': 123})
        assert response.status_code == 200
        assert response.data.get('unmarked') == 2

        assert not WatchEntry.objects.filter(user=user, media_type='episode', tmdb_id=123).exists()
        assert WatchEntry.objects.filter(user=user, media_type='episode', tmdb_id=456).exists()
        assert WatchEntry.objects.filter(user=user2, media_type='episode', tmdb_id=123).exists()

    def test_mark_show_watched_marks_every_season_once(self, user, auth_client, user2, tmdb_noop):
        show = TVShow.objects.create(tmdb_id=330, name='Whole Show', number_of_seasons=2)
        for number in (0, 1, 2):
            season = Season.objects.create(show=show, tmdb_id=3300 + number, season_number=number, name=f'S{number}')
            for episode_number in (1, 2):
                Episode.objects.create(season=season, tmdb_id=33000 + number * 10 + episode_number, episode_number=episode_number, name='E', air_date=date(2020, 1, 1))
        WatchEntry.objects.create(user=user, media_type='episode', tmdb_id=330, season_number=1, episode_number=1)

        with patch('tracking.views.episodes.refresh_show_status', wraps=refresh_show_status) as refresh:
            response = auth_client.post('/api/tracking/shows/mark/', {'tmdb_id': 330})

        assert response.status_code == 200
        assert refresh.call_count == 1
        assert {(row['season_number'], row['episode_number']) for row in response.data['episodes']} == {(s, e) for s in (1, 2) for e in (1, 2)}
        assert not WatchEntry.objects.filter(user=user, tmdb_id=330, season_number=0).exists()

    def test_mark_show_and_season_use_each_episode_release_date(self, user, auth_client, user2, tmdb_noop):
        show = TVShow.objects.create(tmdb_id=331, name='Release Show', number_of_seasons=1)
        season = Season.objects.create(show=show, tmdb_id=3311, season_number=1, name='S1')
        Episode.objects.create(season=season, tmdb_id=33111, episode_number=1, name='E1', air_date=date(2024, 1, 5))
        broadcast = datetime(2024, 1, 12, 21, 0, tzinfo=UTC)
        Episode.objects.create(
            season=season, tmdb_id=33112, episode_number=2, name='E2', air_date=date(2024, 1, 12), broadcast_start=broadcast,
        )
        Episode.objects.create(season=season, tmdb_id=33113, episode_number=3, name='E3', air_date=timezone.localdate() + timedelta(days=30))

        for url, payload in (
            ('/api/tracking/shows/mark/', {'tmdb_id': 331}),
            ('/api/tracking/seasons/mark/', {'tmdb_id': 331, 'season_number': 1}),
        ):
            WatchEntry.objects.filter(user=user, tmdb_id=331).delete()
            response = auth_client.post(url, {**payload, 'watched_at': 'release_date'}, format='json')
            assert response.status_code == 200
            watched = {e.episode_number: e.watched_at for e in WatchEntry.objects.filter(user=user, tmdb_id=331)}
            assert timezone.localtime(watched[1]).date() == date(2024, 1, 5)
            assert watched[2] == broadcast
            assert 3 not in watched

    def test_mark_season_and_show_skip_unreleased_episodes(self, user, auth_client, user2, tmdb_noop):
        show = TVShow.objects.create(tmdb_id=332, name='Airing Show', number_of_seasons=1)
        regular = Season.objects.create(show=show, tmdb_id=3321, season_number=1, name='S1')
        specials = Season.objects.create(show=show, tmdb_id=3320, season_number=0, name='Specials')
        tomorrow = timezone.localdate() + timedelta(days=1)
        Episode.objects.create(season=regular, tmdb_id=33211, episode_number=1, name='Aired', air_date=date(2020, 1, 1))
        Episode.objects.create(season=regular, tmdb_id=33212, episode_number=2, name='Upcoming', air_date=tomorrow)
        Episode.objects.create(season=regular, tmdb_id=33213, episode_number=3, name='Undated')
        Episode.objects.create(season=specials, tmdb_id=33201, episode_number=1, name='Upcoming Special', air_date=tomorrow)

        season_response = auth_client.post('/api/tracking/seasons/mark/', {'tmdb_id': 332, 'season_number': 1})
        special_response = auth_client.post('/api/tracking/seasons/mark/', {'tmdb_id': 332, 'season_number': 0})
        WatchEntry.objects.filter(user=user, tmdb_id=332).delete()
        show_response = auth_client.post('/api/tracking/shows/mark/', {'tmdb_id': 332})

        assert season_response.data['marked'] == 1
        assert special_response.data['marked'] == 0
        assert show_response.data['marked'] == 1
        assert list(WatchEntry.objects.filter(user=user, tmdb_id=332).values_list('season_number', 'episode_number')) == [(1, 1)]

    def test_mark_show_watched_validates_input(self, user, auth_client, user2, tmdb_noop):
        assert auth_client.post('/api/tracking/shows/mark/', {}).status_code == 400
        assert auth_client.post('/api/tracking/shows/mark/', {'tmdb_id': 999999}).status_code == 404

    def test_bulk_unmark_refreshes_show_status_once(self, user, auth_client, user2, tmdb_noop):
        show = TVShow.objects.create(tmdb_id=321, name='Bulk Show')
        season = Season.objects.create(show=show, tmdb_id=3211, season_number=1, name='Season 1')
        for number in range(1, 6):
            Episode.objects.create(season=season, tmdb_id=32110 + number, episode_number=number, name=f'E{number}')
            WatchEntry.objects.create(
                user=user, media_type='episode', tmdb_id=321, season_number=1, episode_number=number,
            )
        assert UserMediaStatus.objects.shows().filter(user=user, tmdb_id=321).exists()

        for url, payload in (
            ('/api/tracking/seasons/unmark/', {'tmdb_id': 321, 'season_number': 1}),
            ('/api/tracking/shows/unmark/', {'tmdb_id': 321}),
        ):
            with patch('tracking.views.episodes.refresh_show_status', wraps=refresh_show_status) as refresh, patch('tracking.signals.refresh_show_status') as per_row_refresh:
                response = auth_client.post(url, payload)
                assert response.status_code == 200
                assert refresh.call_count == 1 if response.data['unmarked'] else 0
                per_row_refresh.assert_not_called()
            WatchEntry.objects.bulk_create([
                WatchEntry(user=user, media_type='episode', tmdb_id=321, season_number=1, episode_number=n)
                for n in range(1, 6)
            ])

        auth_client.post('/api/tracking/shows/unmark/', {'tmdb_id': 321})
        assert not UserMediaStatus.objects.shows().filter(user=user, tmdb_id=321, status='watched').exists()

    def test_mark_season_watched_updates_library_stats(self, user, auth_client, user2, tmdb_noop):
        show = TVShow.objects.create(tmdb_id=322, name='Stats Show')
        season = Season.objects.create(show=show, tmdb_id=3221, season_number=1, name='Season 1')
        Episode.objects.create(season=season, tmdb_id=32211, episode_number=1, name='E1', air_date=date(2020, 1, 1))

        response = auth_client.post('/api/tracking/seasons/mark/', {'tmdb_id': 322, 'season_number': 1})

        assert response.status_code == 200
        stats = auth_client.get(f'/api/stats/{user.username}/library/')
        assert stats.data['show_statuses']['watching'] == 1

    def test_unmark_show_watched_requires_tmdb_id(self, user, auth_client, user2, tmdb_noop):
        response = auth_client.post('/api/tracking/shows/unmark/', {})
        assert response.status_code == 400
