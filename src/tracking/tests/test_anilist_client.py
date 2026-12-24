import io
import json
import zipfile
from datetime import timedelta

import pytest
import requests
from django.utils import timezone

from media import anilist as anilist_module
from media.anilist import AniListAuthError, AniListError, anilist
from tracking import anilist_api
from tracking.models import AniListConnection
from tracking.tasks.anilist import anilist_provider
from tracking.tasks.providers.arxmedia import parse_arxmedia_zip

pytestmark = pytest.mark.django_db


class _Response:
    def __init__(self, status_code=200, body=None, headers=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._body = body

    def json(self):
        if self._body is None:
            raise ValueError('no body')
        return self._body


def _token_response(mocker, *args, **kwargs):
    return mocker.patch.object(anilist_api.requests, 'post', return_value=_Response(*args, **kwargs))


@pytest.mark.parametrize(
    ('lifetime', 'expected'),
    [(3600, timedelta(hours=1)), (None, timedelta(days=365)), ('soon', timedelta(days=365))],
)
def test_exchanged_code_gives_tokens_with_an_expiry(mocker, lifetime, expected):
    post = _token_response(mocker, body={'access_token': 'access', 'expires_in': lifetime})

    tokens = anilist_api.exchange_code('code', 'http://testserver/callback/')

    assert (tokens.access_token, tokens.refresh_token) == ('access', '')
    assert abs(tokens.access_expires_at - timezone.now() - expected) < timedelta(minutes=1)
    assert post.call_args.kwargs['json']['grant_type'] == 'authorization_code'


def test_refreshing_keeps_the_old_refresh_token_when_none_is_returned(mocker):
    _token_response(mocker, body={'access_token': 'access'})

    assert anilist_api.refresh_tokens('old').refresh_token == 'old'


@pytest.mark.parametrize(
    ('response', 'error'),
    [
        (_Response(401), AniListAuthError),
        (_Response(200, body={}), AniListAuthError),
        (_Response(500), AniListError),
        (_Response(200), AniListError),
    ],
)
def test_token_failures_are_reported(mocker, response, error):
    mocker.patch.object(anilist_api.requests, 'post', return_value=response)

    with pytest.raises(error):
        anilist_api.exchange_code('code', 'http://testserver/callback/')


def test_unreachable_token_server_is_reported(mocker):
    mocker.patch.object(anilist_api.requests, 'post', side_effect=requests.ConnectionError('down'))

    with pytest.raises(AniListError, match='down'):
        anilist_api.refresh_tokens('token')


def test_viewer_without_an_id_is_rejected(mocker):
    mocker.patch.object(anilist, 'graphql', return_value={'Viewer': None})

    with pytest.raises(AniListAuthError):
        anilist_api.fetch_viewer('token')


def test_lists_are_read_chunk_by_chunk(mocker):
    def graphql(query, variables, **kwargs):
        if 'Viewer' in query:
            return {'Viewer': {'id': 7}}
        chunk = variables['chunk']
        entries = [{'mediaId': chunk}]
        return {'MediaListCollection': {'hasNextChunk': chunk == 1, 'lists': [{'entries': entries}]}}

    mocker.patch.object(anilist, 'graphql', side_effect=graphql)

    snapshot = anilist_api.fetch_snapshot('token')

    assert [entry['mediaId'] for entry in snapshot['anime']] == [1, 2]


@pytest.mark.parametrize(
    ('response', 'error'),
    [
        (_Response(400, body={'errors': [{'message': 'Invalid token'}]}), AniListAuthError),
        (_Response(500, body={}), AniListError),
        (_Response(200), AniListError),
        (_Response(200, body=[]), AniListError),
    ],
)
def test_query_failures_are_reported(mocker, response, error):
    mocker.patch.object(anilist._session, 'post', return_value=response)

    with pytest.raises(error):
        anilist.graphql('query {}', {})


def test_unreachable_api_is_reported(mocker):
    mocker.patch.object(anilist._session, 'post', side_effect=requests.ConnectionError('down'))

    with pytest.raises(AniListError, match='down'):
        anilist.graphql('query {}', {})


def test_tasks_slow_down_before_the_limit_is_reached(mocker):
    sleep = mocker.patch.object(anilist_module.time, 'sleep')
    response = _Response(body={'data': {}}, headers={'X-RateLimit-Remaining': '1'})
    mocker.patch.object(anilist._session, 'post', return_value=response)

    anilist.graphql('query {}', {}, wait=True)

    sleep.assert_called_once_with(anilist_module.LOW_REMAINING_PAUSE_SECONDS)


def _connection(user, **extra):
    return AniListConnection.objects.create(
        user=user, access_token='token', anilist_user_id=7, anilist_username='viewer', **extra
    )


def test_rejected_token_is_renewed_with_the_refresh_token(user, mocker):
    connection = _connection(user, refresh_token='refresh', access_expires_at=timezone.now() + timedelta(days=300))
    _token_response(mocker, body={'access_token': 'new', 'refresh_token': 'next'})

    renewed = anilist_provider.refresh(connection.id, stale_access_token='token')

    assert (renewed.access_token, renewed.refresh_token) == ('new', 'next')


def test_fresh_token_is_left_alone(user, mocker):
    connection = _connection(user, access_expires_at=timezone.now() + timedelta(days=300))
    post = _token_response(mocker, body={})

    assert anilist_provider.refresh(connection.id).access_token == 'token'
    post.assert_not_called()


def test_invalid_anime_and_manga_backup_rows_are_skipped():
    rows = [
        'not an object',
        {'media_type': 'movie', 'status': 'current', 'anilist_id': 1},
        {'media_type': 'anime', 'status': 'current'},
        {'media_type': 'anime', 'status': 'current', 'anilist_id': 2},
    ]

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('anime_manga.json', json.dumps(rows))

    parsed = parse_arxmedia_zip(buffer.getvalue())

    assert [record.anilist_id for record in parsed.anime_manga()] == [2]
    assert parsed.invalid_count == 3
