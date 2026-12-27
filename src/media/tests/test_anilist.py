from datetime import date, timedelta

import pytest
from django.utils import timezone

from media import anilist as anilist_module
from media.anilist import (
    AniListError,
    AniListRateLimitError,
    anilist,
    clean_description,
    fuzzy_date,
    media_fields,
    store_media,
)
from media.models import AniListMedia
from media.tasks import refresh_tracked_anilist_media
from stats.anime_manga import anime_manga_stats
from tracking.models import AnimeMangaEntry

pytestmark = pytest.mark.django_db


def _node(anilist_id=1, media_type='ANIME', **extra):
    return {
        'id': anilist_id,
        'idMal': anilist_id + 1000,
        'type': media_type,
        'format': 'TV',
        'status': 'FINISHED',
        'title': {'romaji': f'Title {anilist_id}', 'english': f'English {anilist_id}'},
        'startDate': {'year': 2024, 'month': None, 'day': None},
        'episodes': 12,
        **extra,
    }


class _Response:
    def __init__(self, status_code=200, body=None, headers=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._body = body if body is not None else {'data': {}}

    def json(self):
        return self._body


def _respond(mocker, *responses):
    return mocker.patch.object(anilist._session, 'post', side_effect=list(responses))


def test_fields_parse_fuzzy_dates_descriptions_and_formats():
    fields = media_fields(_node(description='One<br>\n<br>\nTwo &amp; <i>three</i>', format=None))

    assert fields['media_type'] == 'anime'
    assert fields['format'] == ''
    assert fields['start_date'] == '2024-01-01'
    assert fields['description'] == 'One\n\nTwo & three'
    assert fuzzy_date({'year': None, 'month': 1, 'day': 1}) is None
    assert clean_description(None) == ''


def test_errors_in_a_successful_response_are_raised(mocker):
    _respond(mocker, _Response(body={'errors': [{'message': 'Broken'}], 'data': None}))

    with pytest.raises(AniListError, match='Broken'):
        anilist.graphql('query {}', {})


def test_tasks_wait_out_rate_limits_and_web_requests_do_not(mocker):
    sleep = mocker.patch.object(anilist_module.time, 'sleep')
    limited = _Response(429, headers={'Retry-After': '30'})
    _respond(mocker, limited, _Response(body={'data': {'ok': True}}), limited)

    assert anilist.graphql('query {}', {}, wait=True) == {'ok': True}
    sleep.assert_called_once_with(30)
    with pytest.raises(AniListRateLimitError):
        anilist.graphql('query {}', {})


@pytest.mark.parametrize('show_adult', [False, True])
def test_search_is_cached_and_filters_adult_titles(mocker, settings, show_adult):
    settings.ANILIST_SHOW_ADULT = show_adult
    post = _respond(mocker, _Response(body={'data': {'Page': {'media': [_node()], 'pageInfo': {}}}}))

    anilist.search('title', 'anime')
    result = anilist.search('title', 'anime')

    assert result['results'][0]['anilist_id'] == 1
    assert post.call_count == 1
    assert ('isAdult' in post.call_args.kwargs['json']['variables']) is not show_adult


def test_search_endpoint_reports_the_user_status(auth_client, user, mocker):
    media = store_media(media_fields(_node()))
    AnimeMangaEntry.objects.create(user=user, media=media, status='current')
    _respond(mocker, _Response(body={'data': {'Page': {'media': [_node()], 'pageInfo': {'hasNextPage': True}}}}))

    response = auth_client.get('/api/media/anilist/search/?q=title&type=anime')

    assert response.status_code == 200
    assert response.data['has_next'] is True
    assert response.data['results'][0]['user_status'] == 'current'
    assert response.data['results'][0]['count'] == 12
    assert auth_client.get('/api/media/anilist/search/?q=a&type=movie').status_code == 400


def test_search_endpoint_answers_503_when_rate_limited(auth_client, mocker):
    _respond(mocker, _Response(429))

    response = auth_client.get('/api/media/anilist/search/?q=title')

    assert response.status_code == 503
    assert response.data['error_code'] == 'ANILIST_RATE_LIMITED'


@pytest.mark.parametrize(('allowed', 'code'), [(False, 404), (True, 200)])
def test_adult_title_page_follows_the_setting(auth_client, mocker, settings, allowed, code):
    settings.ANILIST_SHOW_ADULT = allowed
    _respond(mocker, _Response(body={'data': {'Media': _node(isAdult=True)}}))

    assert auth_client.get('/api/media/anilist/1/').status_code == code


@pytest.mark.parametrize(('allowed', 'code'), [(False, 404), (True, 201)])
def test_adding_an_adult_title_follows_the_setting(auth_client, mocker, settings, allowed, code):
    settings.ANILIST_SHOW_ADULT = allowed
    _respond(mocker, _Response(body={'data': {'Media': _node(isAdult=True)}}))

    response = auth_client.put('/api/tracking/anime-manga/1/', {'status': 'planning'}, format='json')

    assert response.status_code == code


def test_hidden_adult_entries_are_left_out_of_lists_and_stats(auth_client, user, mocker, settings):
    settings.ANILIST_SHOW_ADULT = True
    _respond(mocker, _Response(body={'data': {'Media': _node(isAdult=True)}}))
    auth_client.put('/api/tracking/anime-manga/1/', {'status': 'planning'}, format='json')
    settings.ANILIST_SHOW_ADULT = False

    assert auth_client.get('/api/tracking/anime-manga/').data['count'] == 0
    assert anime_manga_stats(user.id)['anime']['total'] == 0


def test_detail_hides_adult_cards_and_falls_back_to_the_stored_copy(auth_client, mocker, settings):
    settings.ANILIST_SHOW_ADULT = False
    card = {'id': 2, 'type': 'MANGA', 'title': {'romaji': 'Other'}, 'isAdult': False}
    adult = {**card, 'id': 3, 'isAdult': True}
    node = _node(
        relations={'edges': [{'relationType': 'SEQUEL', 'node': card}, {'node': adult}]},
        characters={'edges': [{'role': 'MAIN', 'node': {'id': 7, 'name': {'full': 'Spike'}}, 'voiceActors': [{'name': {'full': 'Koichi'}}]}]},
        studios={'nodes': [{'name': 'Sunrise'}]},
    )
    _respond(mocker, _Response(body={'data': {'Media': node}}))

    response = auth_client.get('/api/media/anilist/1/')

    assert response.status_code == 200
    assert [(row['anilist_id'], row['relation_type']) for row in response.data['relations']] == [(2, 'SEQUEL')]
    assert response.data['entry'] is None
    assert (response.data['relations'][0]['user_status'], response.data['relations'][0]['user_score']) == (None, None)
    assert [(row['name'], row['voice_actor']) for row in response.data['characters']] == [('Spike', 'Koichi')]
    assert (response.data['studios'], response.data['staff']) == (['Sunrise'], [])
    assert response.data['mal_url'] == 'https://myanimelist.net/anime/1001'

    mocker.patch.object(anilist, 'media_detail', side_effect=AniListError('down'))
    assert auth_client.get('/api/media/anilist/1/').status_code == 200
    assert auth_client.get('/api/media/anilist/99/').status_code == 502


@pytest.mark.parametrize(
    ('response', 'code'),
    [(_Response(body={'data': {'Media': None}}), 404), (_Response(500), 502)],
)
def test_refresh_reports_why_it_failed(auth_client, mocker, response, code):
    _respond(mocker, response)

    assert auth_client.post('/api/media/anilist/1/refresh/').status_code == code


def test_rate_limit_response_does_not_echo_the_exception(auth_client, mocker):
    mocker.patch.object(anilist, 'media_detail', side_effect=AniListRateLimitError('internal details'))

    response = auth_client.post('/api/media/anilist/1/refresh/')

    assert response.status_code == 503
    assert response.data == {
        'error_code': 'ANILIST_RATE_LIMITED',
        'detail': 'AniList is rate limiting requests. Try again in a minute.',
    }


def test_refresh_stores_the_new_copy(auth_client, mocker):
    store_media(media_fields(_node()))
    _respond(mocker, _Response(body={'data': {'Media': _node(episodes=24)}}))

    assert auth_client.post('/api/media/anilist/1/refresh/').status_code == 200
    assert AniListMedia.objects.get(anilist_id=1).episodes == 24


def test_many_titles_are_stored_page_by_page(mocker):
    def page(anilist_id, has_next):
        return _Response(body={'data': {'Page': {'media': [_node(anilist_id)], 'pageInfo': {'hasNextPage': has_next}}}})

    _respond(mocker, page(1, True), page(2, False))

    assert anilist.sync_many([1, 2], wait=False) == 2
    assert AniListMedia.objects.count() == 2


def test_detail_resyncs_stale_titles(auth_client, mocker):
    store_media(media_fields(_node()))
    AniListMedia.objects.update(synced_at=timezone.now() - timedelta(days=2))
    _respond(mocker, _Response(body={'data': {'Media': _node(episodes=24)}}))

    assert auth_client.get('/api/media/anilist/1/').data['episodes'] == 24


def test_daily_refresh_only_covers_tracked_titles_that_can_change(user, mocker):
    airing = store_media(media_fields(_node(1, status='RELEASING')))
    finished = store_media(media_fields(_node(2)))
    store_media(media_fields(_node(3, status='RELEASING')))
    for media in (airing, finished):
        AnimeMangaEntry.objects.create(user=user, media=media, status='current')
    sync = mocker.patch.object(anilist, 'sync_many', return_value=1)

    assert refresh_tracked_anilist_media() == {'tracked': 1, 'refreshed': 1}
    sync.assert_called_once_with([1])
    assert AniListMedia.objects.get(anilist_id=1).start_date == date(2024, 1, 1)
