"""Changes made here that are sent to WeTrakr, and the log of those that did not arrive."""

from datetime import UTC, date, datetime

import pytest

from media.models import Episode, Season, TVShow
from media.tests.factories import MovieFactory
from tracking.models import UserMediaStatus, WatchEntry, WetrakrFailedSend
from tracking.tests.test_wetrakr import _connection
from tracking.wetrakr_api import WetrakrAuthError, WetrakrError
from tracking.wetrakr_sync import retry_failed_sends, send_to_wetrakr

pytestmark = pytest.mark.django_db

FIRST = '2026-01-02T03:04:05Z'
FIRST_PARSED = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
FIRST_SENT = '2026-01-02T03:04:05.000Z'
SECOND = '2026-02-03T04:05:06Z'
SECOND_PARSED = datetime(2026, 2, 3, 4, 5, 6, tzinfo=UTC)
FAILED_URL = '/api/tracking/wetrakr/failed-sends/'


@pytest.fixture
def client(mocker):
    return mocker.patch('tracking.wetrakr_sync.WetrakrClient').return_value


@pytest.fixture
def connection(user, client):
    return _connection(user, two_way_sync=True)


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    """Run what would happen once the request commits."""
    return lambda: django_capture_on_commit_callbacks(execute=True)


@pytest.fixture
def send(user, commit):
    def _send(action, *args, media_type='tv', tmdb_id=5):
        with commit():
            send_to_wetrakr(user, action, media_type, tmdb_id, *args)

    return _send


def _logged():
    return [(entry.action, entry.args, entry.attempts) for entry in WetrakrFailedSend.objects.all()]


def _post(auth_client, commit, path, **data):
    with commit():
        response = auth_client.post(f'/api/tracking/{path}', data, format='json')
    assert response.status_code < 400, response.data
    return response


class TestActions:
    def test_a_single_episode(self, mocker, auth_client, connection, client, commit, tmdb_noop):
        episode = {'tmdb_id': 5, 'season_number': 1, 'episode_number': 2}

        _post(auth_client, commit, 'episodes/mark/', **episode, watched_at=FIRST)
        _post(auth_client, commit, 'episodes/mark/', **episode, watched_at=FIRST)
        _post(auth_client, commit, 'episodes/mark/', **episode, watched_at=SECOND)
        _post(auth_client, commit, 'episodes/unmark/', **episode)

        assert client.method_calls == [
            mocker.call.add_plays('tv', 5, [(1, 2, FIRST_PARSED)]),
            mocker.call.move_play('tv', 5, 1, 2, FIRST_PARSED, SECOND_PARSED),
            mocker.call.remove_plays('tv', 5, [(1, 2, SECOND_PARSED)]),
        ]

    def test_a_season_sends_only_what_is_new(
        self, mocker, user, auth_client, connection, client, commit, tmdb_noop
    ):
        show = TVShow.objects.create(tmdb_id=6, name='Show')
        season = Season.objects.create(show=show, tmdb_id=60, season_number=1, name='Season 1')
        for number in (1, 2):
            Episode.objects.create(
                season=season, tmdb_id=600 + number, episode_number=number, name='E', air_date=date(2020, 1, 1)
            )
        WatchEntry.objects.create(user=user, media_type='episode', tmdb_id=6, season_number=1, episode_number=1)

        _post(auth_client, commit, 'seasons/mark/', tmdb_id=6, season_number=1, watched_at=FIRST)

        assert client.method_calls == [mocker.call.add_plays('tv', 6, [(1, 2, FIRST_PARSED)])]

    def test_rating_drop_and_plan(self, mocker, user, auth_client, connection, client, commit, tmdb_noop):
        movie = MovieFactory()

        _post(auth_client, commit, 'media/drop/', media_type='movie', tmdb_id=movie.tmdb_id)
        _post(auth_client, commit, 'watchlist/', media_type='movie', tmdb_id=movie.tmdb_id)
        assert client.method_calls == [
            mocker.call.set_dropped('movie', movie.tmdb_id),
        ]

        client.reset_mock()
        _post(auth_client, commit, 'history/', media_type='movie', tmdb_id=movie.tmdb_id, watched_at=FIRST)
        _post(auth_client, commit, 'ratings/', media_type='movie', tmdb_id=movie.tmdb_id, score=8)
        assert client.method_calls == [
            mocker.call.remove_dropped('movie', movie.tmdb_id),
            mocker.call.add_plays('movie', movie.tmdb_id, [(None, None, FIRST_PARSED)]),
            mocker.call.set_rating('movie', movie.tmdb_id, 8),
        ]

    def test_watching_a_dropped_title_removes_the_drop_first(self, auth_client, connection, client, commit, tmdb_noop):
        movie = MovieFactory()
        _post(auth_client, commit, 'media/drop/', media_type='movie', tmdb_id=movie.tmdb_id)
        client.reset_mock()

        _post(auth_client, commit, 'history/', media_type='movie', tmdb_id=movie.tmdb_id)

        assert [name for name, _args, _kwargs in client.method_calls] == ['remove_dropped', 'add_plays']

    def test_imports_only_sends_nothing(self, user, auth_client, client, commit):
        _connection(user)

        _post(auth_client, commit, 'media/drop/', media_type='movie', tmdb_id=10)

        assert client.method_calls == []


class TestFailLog:
    def test_a_failure_is_logged_and_the_change_kept(self, user, auth_client, connection, client, commit):
        client.set_dropped.side_effect = WetrakrError('down')

        _post(auth_client, commit, 'media/drop/', media_type='movie', tmdb_id=11)

        assert UserMediaStatus.objects.filter(user=user, tmdb_id=11, status='dropped').exists()
        assert _logged() == [('set_dropped', [], 1)]

    def test_a_later_change_is_sent_despite_a_logged_one(self, connection, client, send):
        client.add_plays.side_effect = [WetrakrError('down'), None]

        send('add_plays', [(1, 1, FIRST_PARSED)])
        send('add_plays', [(1, 2, FIRST_PARSED)])

        assert client.add_plays.call_count == 2
        assert _logged() == [('add_plays', [[[1, 1, FIRST_SENT]]], 1)]

    def test_revoked_access_asks_to_reconnect_without_spending_attempts(self, mocker, connection, client, send):
        client.set_rating.side_effect = WetrakrAuthError('revoked')
        refresh = mocker.patch('tracking.wetrakr_sync.refresh_tokens', side_effect=WetrakrAuthError('revoked'))

        send('set_rating', 8)

        connection.refresh_from_db()
        assert connection.needs_reconnect
        refresh.assert_called_once_with(mocker.ANY)
        assert _logged() == [('set_rating', [8], 0)]

    def test_retries_stop_after_three_failures(self, connection, client):
        client.set_rating.side_effect = WetrakrError('down')
        connection.failed_sends.create(action='set_rating', media_type='tv', tmdb_id=5, args=[3], attempts=1)

        for _ in range(4):
            retry_failed_sends()

        assert client.set_rating.call_count == 2
        assert _logged() == [('set_rating', [3], 3)]

    def test_retry_removes_what_arrives(self, connection, client):
        connection.failed_sends.create(action='set_rating', media_type='tv', tmdb_id=5, args=[3], attempts=1)

        retry_failed_sends()

        client.set_rating.assert_called_once_with('tv', 5, 3)
        assert _logged() == []

    def test_try_now_sends_only_that_entry(self, mocker, auth_client, connection, client):
        connection.failed_sends.create(action='set_dropped', media_type='tv', tmdb_id=5, args=[], attempts=1)
        later = connection.failed_sends.create(action='set_rating', media_type='tv', tmdb_id=5, args=[3])

        assert auth_client.post(f'{FAILED_URL}{later.id}/retry/').status_code == 204

        assert client.method_calls == [mocker.call.set_rating('tv', 5, 3)]
        assert _logged() == [('set_dropped', [], 1)]

    def test_a_failed_try_now_returns_the_entry(self, auth_client, connection, client):
        client.set_rating.side_effect = WetrakrError('down')
        entry = connection.failed_sends.create(action='set_rating', media_type='tv', tmdb_id=5, args=[3], attempts=3)

        response = auth_client.post(f'{FAILED_URL}{entry.id}/retry/')

        assert (response.data['attempts'], response.data['stopped']) == (4, True)

    def test_the_list_is_the_users_own(self, auth_client, user2, connection):
        connection.failed_sends.create(action='set_rating', media_type='tv', tmdb_id=5, args=[3], attempts=3)
        other = _connection(user2).failed_sends.create(action='set_rating', media_type='tv', tmdb_id=5, args=[1])
        TVShow.objects.create(tmdb_id=5, name='Show')

        response = auth_client.get(FAILED_URL)

        assert [(row['title'], row['stopped']) for row in response.data] == [('Show', True)]
        assert auth_client.post(f'{FAILED_URL}{other.id}/retry/').status_code == 404

    def test_delete_removes_only_the_users_own(self, auth_client, user2, connection):
        entry = connection.failed_sends.create(action='set_rating', media_type='tv', tmdb_id=5, args=[3])
        other = _connection(user2).failed_sends.create(action='set_rating', media_type='tv', tmdb_id=5, args=[1])

        assert auth_client.delete(f'{FAILED_URL}{other.id}/').status_code == 404
        assert auth_client.delete(f'{FAILED_URL}{entry.id}/').status_code == 204

        assert list(WetrakrFailedSend.objects.all()) == [other]

    def test_turning_two_way_sync_off_empties_the_log(self, auth_client, connection):
        connection.failed_sends.create(action='set_rating', media_type='tv', tmdb_id=5, args=[3])

        response = auth_client.patch('/api/tracking/wetrakr/settings/', {'two_way_sync': False}, format='json')

        assert response.data['two_way_sync'] is False
        assert _logged() == []
