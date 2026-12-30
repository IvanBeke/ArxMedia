"""The WeTrakr API client and the parser of the snapshots it fetches."""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
import requests
from django.utils import timezone

from tracking import wetrakr_api as client_module
from tracking.import_records import RatingRecord, StatusRecord, WatchEntryRecord
from tracking.tasks.providers.wetrakr_api import parse_wetrakr_api_snapshot
from tracking.wetrakr_api import (
    FAVORITES,
    LISTS,
    RATINGS,
    SYNC_GROUPS,
    TRACKING,
    WetrakrAuthError,
    WetrakrClient,
    WetrakrError,
    WetrakrLockedListError,
    build_authorize_url,
    exchange_code,
    fetch_snapshot,
    new_pkce_pair,
    refresh_tokens,
    revoke_tokens,
)

WHEN = '2026-01-02T03:04:05.000Z'
WHEN_PARSED = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def _parse(*groups, **sections):
    return parse_wetrakr_api_snapshot(json.dumps({'version': 1, 'groups': list(groups), **sections}).encode())


def _row(tmdb=1, **fields):
    return {'ids': {'tmdb': tmdb}, **fields}


def _codes(parsed):
    return [warning['code'] for warning in parsed.report['warnings']]


class TestParsePlays:
    def test_movie_and_episode_plays(self):
        parsed = _parse(
            TRACKING,
            plays=[
                _row(10, target='movies', watched_at=WHEN),
                _row(20, target='movies', watched_at=WHEN, watched_at_unknown=True),
                _row(30, target='episodes', show_ids={'tmdb': 5}, season_number=0, number=2, watched_at=WHEN),
            ],
        )

        assert parsed.records == (
            WatchEntryRecord('movie', 10, WHEN_PARSED, origin='plays'),
            WatchEntryRecord('movie', 20, None, origin='plays'),
            WatchEntryRecord('episode', 5, WHEN_PARSED, season_number=0, episode_number=2, origin='plays'),
        )
        assert parsed.show_ids_for_metadata == {5}
        assert parsed.collections_present == {'watch_history'}

    def test_episode_without_show_id_is_resolved_later(self):
        parsed = _parse(TRACKING, plays=[_row(30, target='episodes', season_number=1, number=3)])

        [episode] = parsed.unresolved_episodes
        assert (episode.episode_tmdb_id, episode.season_number, episode.episode_number) == (30, 1, 3)
        assert parsed.records == ()

    @pytest.mark.parametrize(
        ('row', 'code'),
        [
            ({'target': 'movies'}, 'missing_tmdb_id'),
            ({'target': 'episodes', 'season_number': 1, 'number': 1}, 'missing_tmdb_id'),
            (_row(target='episodes', number=1), 'missing_episode_number'),
            (_row(target='episodes', season_number=1, number=0), 'missing_episode_number'),
        ],
    )
    def test_invalid_plays_are_reported(self, row, code):
        parsed = _parse(TRACKING, plays=[row])

        assert (parsed.records, parsed.unresolved_episodes, _codes(parsed)) == ((), (), [code])


class TestParseStatuses:
    @pytest.mark.parametrize(
        ('list_name', 'status'),
        [
            ('planning', 'plan_to_watch'),
            ('watching', 'watching'),
            ('waiting', 'watching'),
            ('hold', 'watching'),
            ('dropped', 'dropped'),
            ('watched', 'watched'),
        ],
    )
    def test_each_list_maps_to_a_status(self, list_name, status):
        parsed = _parse(TRACKING, statuses=[_row(5, type='show', list=list_name, tracked_at=WHEN)])

        assert parsed.records == (StatusRecord('tv', 5, status, WHEN_PARSED, origin='statuses'),)
        assert parsed.show_ids_for_metadata == {5}
        assert ('watchlist' in parsed.collections_present) is (status == 'plan_to_watch')

    @pytest.mark.parametrize(
        ('row', 'code'),
        [
            (_row(type='person', list='planning'), 'unsupported_media_type'),
            ({'type': 'movie', 'list': 'planning'}, 'missing_tmdb_id'),
            (_row(type='movie', list='unknown'), 'unsupported_status'),
        ],
    )
    def test_invalid_statuses_are_reported(self, row, code):
        parsed = _parse(TRACKING, statuses=[row])

        assert (parsed.records, _codes(parsed)) == ((), [code])


def test_collects_wetrakr_ids_of_movies_and_shows():
    parsed = _parse(
        TRACKING,
        RATINGS,
        plays=[
            _row(10, target='movies', id=100, watched_at=WHEN),
            _row(30, target='episodes', id=300, show_id=500, show_ids={'tmdb': 5}, season_number=1, number=2),
        ],
        statuses=[_row(6, type='show', list='watching', id=600)],
        ratings=[_row(11, type='movie', id=110, rating=7, rated_at=WHEN)],
    )

    assert parsed.wetrakr_ids == {'movie': {10: 100, 11: 110}, 'tv': {5: 500, 6: 600}}


class TestParseRatingsAndLists:
    def test_scores_are_rounded_half_up_and_removed_rows_skipped(self):
        parsed = _parse(
            RATINGS,
            ratings=[
                _row(1, type='movie', rating=7.5, rated_at=WHEN),
                _row(2, type='movie', rating=6, rated_at=WHEN, status='removed'),
            ],
        )

        assert parsed.records == (RatingRecord('movie', 1, 8, WHEN_PARSED, origin='ratings'),)
        assert parsed.report['skipped_removed'] == 1

    @pytest.mark.parametrize(
        'fields', [{'rating': 0, 'rated_at': WHEN}, {'rating': 'x', 'rated_at': WHEN}, {'rating': 5}]
    )
    def test_invalid_ratings_are_reported(self, fields):
        parsed = _parse(RATINGS, ratings=[_row(type='movie', **fields)])

        assert (parsed.records, _codes(parsed)) == ((), ['invalid_rating'])

    def test_favorites_become_a_private_list_ordered_by_position(self):
        parsed = _parse(
            FAVORITES,
            favorites=[
                _row(1, type='movie', favorited_at=WHEN),
                _row(2, type='show', status='removed'),
                _row(3, type='show', favorited_at=WHEN),
            ],
        )

        [favorites] = parsed.lists
        assert (favorites.name, favorites.privacy) == ('Favorites (WeTrakr)', 'private')
        assert [(item.media_type, item.tmdb_id, item.custom_order) for item in favorites.items] == [
            ('movie', 1, 0),
            ('tv', 3, 2),
        ]

    def test_list_items_follow_their_rank_and_skip_duplicates(self):
        items = [
            _row(1, type='movie', list_item_rank=2, list_item_created_at=WHEN),
            _row(1, type='movie'),
            _row(2, type='show'),
        ]

        parsed = _parse(LISTS, lists=[{'name': ' Best ', 'description': 'Top', 'items': items}])

        [best] = parsed.lists
        assert (best.name, best.description) == ('Best', 'Top')
        assert [(item.tmdb_id, item.custom_order) for item in best.items] == [(1, 1), (2, 2)]
        assert best.items[0].added_at == WHEN_PARSED
        assert _codes(parsed) == ['duplicate_list_item']

    def test_unusable_lists_are_reported_or_preserved(self):
        parsed = _parse(
            LISTS,
            lists=[
                {'name': ''},
                {'name': 'x' * 201},
                {'name': 'Secret', 'locked': True},
                {'name': 'Old', 'status': 'removed'},
            ],
        )

        assert parsed.lists == ()
        assert parsed.preserved_list_names == {'secret'}
        assert _codes(parsed) == ['invalid_list_name', 'invalid_list_name', 'locked_list']

    def test_only_the_requested_groups_are_read(self):
        parsed = _parse(RATINGS, plays=[_row(target='movies')])

        assert (parsed.records, parsed.collections_present) == ((), frozenset())

    @pytest.mark.parametrize(('content', 'error'), [(b'not json', ValueError), (b'{}', TypeError)])
    def test_rejects_something_that_is_not_a_snapshot(self, content, error):
        with pytest.raises(error):
            parse_wetrakr_api_snapshot(content)


def _response(status=200, body=None, headers=None):
    response = requests.Response()
    response.status_code = status
    response._content = b'not json' if body is None else json.dumps(body).encode()
    response.headers.update(headers or {})
    return response


@pytest.fixture
def http(mocker, settings):
    settings.WETRAKR_CLIENT_ID = 'client-id'
    settings.WETRAKR_CLIENT_SECRET = 'secret'
    settings.WETRAKR_API_URL = 'https://wetrakr.test'
    mocker.patch.object(client_module.time, 'sleep')
    return mocker.patch('requests.Session.request')


class TestRequests:
    def test_reads_send_the_key_and_token(self, http):
        http.return_value = _response(body={'a': 1})

        assert WetrakrClient('token').last_activities() == {'a': 1}

        headers = http.call_args.kwargs['headers']
        assert (headers['wetrakr-api-key'], headers['Authorization']) == ('client-id', 'Bearer token')

    def test_retries_rate_limits_and_network_errors(self, http):
        http.side_effect = [
            requests.ConnectionError(),
            _response(429, {}, {'Retry-After': '90'}),
            _response(body={}),
        ]

        assert WetrakrClient('token').last_activities() == {}

        assert [call.args[0] for call in client_module.time.sleep.call_args_list] == [2, 30]

    def test_a_spent_daily_quota_is_not_retried(self, http):
        http.return_value = _response(429, {'error': {'code': 'QUOTA_EXCEEDED', 'message': 'Come back tomorrow'}})

        with pytest.raises(WetrakrError, match='Come back tomorrow'):
            WetrakrClient('token').last_activities()

        assert http.call_count == 1

    @pytest.mark.parametrize(
        ('status', 'error'), [(401, WetrakrAuthError), (420, WetrakrLockedListError), (500, WetrakrError)]
    )
    def test_error_statuses(self, http, status, error):
        http.return_value = _response(status, {'error': 'nope', 'message': 'No'})

        with pytest.raises(error) as raised:
            WetrakrClient('token').last_activities()

        assert (type(raised.value), raised.value.code, raised.value.message) == (error, 'nope', 'No')

    def test_gives_up_after_three_network_errors(self, http):
        http.side_effect = requests.ConnectionError()

        with pytest.raises(WetrakrError, match='Could not reach'):
            WetrakrClient('token').last_activities()

        assert http.call_count == 3

    def test_unreadable_answer(self, http):
        http.return_value = _response()

        with pytest.raises(WetrakrError, match='unreadable'):
            WetrakrClient('token').last_activities()

    @pytest.mark.parametrize(
        ('send', 'path', 'body'),
        [
            (
                lambda client: client.add_plays('movie', 1, [(None, None, WHEN_PARSED)]),
                '/sync/tracking',
                {'movies': [{'ids': {'tmdb': 1}, 'status': 'watched', 'tracked_at': WHEN}], 'allow_rewatch': False},
            ),
            (
                lambda client: client.add_plays('tv', 2, [(1, 3, WHEN_PARSED), (2, 1, None)]),
                '/sync/tracking',
                {
                    'shows': [{'ids': {'tmdb': 2}, 'seasons': [
                        {'number': 1, 'episodes': [{'number': 3, 'status': 'watched', 'tracked_at': WHEN}]},
                        {'number': 2, 'episodes': [{'number': 1, 'status': 'watched', 'tracked_at_unknown': True}]},
                    ]}],
                    'allow_rewatch': False,
                },
            ),
            (
                lambda client: client.remove_plays('movie', 1, [(None, None, WHEN_PARSED)]),
                '/sync/tracking/remove',
                {'movies': [{'ids': {'tmdb': 1}, 'status': 'watched'}]},
            ),
            (
                lambda client: client.move_play('movie', 1, None, None, WHEN_PARSED, WHEN_PARSED + timedelta(days=1)),
                '/sync/tracking/update',
                {'movies': [{
                    'ids': {'tmdb': 1}, 'status': 'watched', 'tracked_at': WHEN,
                    'updated_tracked_at': '2026-01-03T03:04:05.000Z',
                }]},
            ),
            (
                lambda client: client.set_dropped('tv', 2),
                '/sync/tracking',
                {'shows': [{'ids': {'tmdb': 2}, 'status': 'dropped'}]},
            ),
            (
                lambda client: client.set_rating('movie', 1, 8),
                '/sync/ratings',
                {'movies': [{'ids': {'tmdb': 1}, 'rating': 8}]},
            ),
        ],
    )
    def test_writes(self, http, send, path, body):
        http.return_value = _response(body={})

        send(WetrakrClient('token'))

        assert http.call_args.args == ('POST', f'https://wetrakr.test{path}')
        assert http.call_args.kwargs['json'] == body

    def test_a_play_without_a_date_is_replaced_instead_of_moved(self, http):
        http.return_value = _response(body={})

        WetrakrClient('token').move_play('movie', 1, None, None, None, WHEN_PARSED)

        assert [call.args[1].removeprefix('https://wetrakr.test') for call in http.call_args_list] == [
            '/sync/tracking/remove', '/sync/tracking',
        ]

    @pytest.mark.parametrize(
        'answer',
        [{'notFound': {'movies': [{'ids': {'tmdb': 1}}]}}, {'errored': {'movies': [{'error': 'Nothing to update'}]}}],
    )
    def test_refused_items_raise(self, http, answer):
        http.return_value = _response(body=answer)

        with pytest.raises(WetrakrError, match='refused'):
            WetrakrClient('token').add_plays('movie', 1, [(None, None, None)])

    def test_what_is_already_so_is_accepted(self, http):
        client = WetrakrClient('token')
        http.return_value = _response(body={'errored': {'movies': [{'error': 'Already watched!'}]}})
        client.add_plays('movie', 1, [(None, None, None)])
        http.return_value = _response(body={'errored': {'movies': [{'error': 'Nothing to remove'}]}})
        client.remove_plays('movie', 1, [(None, None, None)])

    def test_follows_cursors_and_page_numbers(self, http):
        pages = [
            _response(body=[{'n': 1}], headers={'X-Pagination-Next': 'cursor'}),
            _response(body=[{'n': 2}], headers={'X-Pagination-Page': '1', 'X-Pagination-Page-Count': '2'}),
            _response(body=[{'n': 3}], headers={'X-Pagination-Page': '2', 'X-Pagination-Page-Count': '2'}),
        ]
        queries = []

        def answer(*args, **kwargs):
            queries.append(dict(kwargs['params']))
            return pages[len(queries) - 1]

        http.side_effect = answer

        rows = WetrakrClient('token').ratings('movies', datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC))

        assert rows == [{'n': 1}, {'n': 2}, {'n': 3}]
        assert queries[0]['from_date'] == '2026-01-02T03:04:05.000Z'
        assert queries[1]['after'] == 'cursor'
        assert (queries[2]['page'], 'after' in queries[2]) == (2, False)


class TestTokens:
    def test_authorize_url_carries_the_pkce_challenge(self, http):
        verifier, challenge = new_pkce_pair()

        url = urlparse(build_authorize_url('https://app.test/back', 'state', challenge))
        query = parse_qs(url.query)

        assert (url.netloc, url.path) == ('wetrakr.test', '/oauth/authorize')
        assert (query['code_challenge'], query['code_challenge_method']) == ([challenge], ['S256'])
        assert verifier != challenge

    def test_exchange_returns_tokens_with_their_expiry(self, http):
        http.return_value = _response(body={'access_token': 'a', 'refresh_token': 'r', 'expires_in': 3600})

        tokens = exchange_code('code', 'verifier')

        assert (tokens.access_token, tokens.refresh_token) == ('a', 'r')
        assert tokens.access_expires_at - timezone.now() <= timedelta(hours=1)
        assert http.call_args.kwargs['json']['client_secret'] == 'secret'

    def test_refresh_keeps_the_old_refresh_token_when_none_is_sent(self, http):
        http.return_value = _response(body={'access_token': 'a'})

        assert refresh_tokens('old').refresh_token == 'old'

    @pytest.mark.parametrize('call', [lambda: exchange_code('code', 'verifier'), lambda: refresh_tokens('old')])
    def test_a_rejected_grant_is_an_auth_error(self, http, call):
        http.return_value = _response(400, {'error': 'invalid_grant'})

        with pytest.raises(WetrakrAuthError):
            call()

    def test_an_answer_without_tokens_is_an_auth_error(self, http):
        http.return_value = _response(body={})

        with pytest.raises(WetrakrAuthError):
            exchange_code('code', 'verifier')

    @pytest.mark.parametrize(('status', 'revoked'), [(200, True), (401, False)])
    def test_revoke_never_fails(self, http, status, revoked):
        http.return_value = _response(status, {'revoked': True})

        assert revoke_tokens('a', 'r') is revoked


def test_snapshot_reads_each_group_and_marks_locked_lists(mocker):
    client = mocker.Mock()
    client.plays.side_effect = lambda target, since: [{'n': target}]
    client.tracking_list.return_value = []
    client.ratings.return_value = []
    client.favorites.return_value = []
    client.lists.return_value = [{'id': 1, 'name': 'Open'}, {'id': 2, 'name': 'Shut'}, {'id': 3, 'locked': True}]
    client.list_items.side_effect = [[{'n': 1}], WetrakrLockedListError('locked')]

    snapshot = fetch_snapshot(client, SYNC_GROUPS)

    assert snapshot['plays'] == [{'n': 'movies', 'target': 'movies'}, {'n': 'episodes', 'target': 'episodes'}]
    assert [(row.get('items'), row['locked']) for row in snapshot['lists']] == [
        ([{'n': 1}], None),
        (None, True),
        (None, True),
    ]
    assert client.tracking_list.call_count == 8
    assert client.list_items.call_count == 2
