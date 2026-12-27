import io
import json
import zipfile
from datetime import date, time, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from django.core.files.base import ContentFile
from django.utils import timezone

from media.anilist import AniListAuthError, anilist, media_fields, store_media
from tracking import anilist_api
from tracking.api_imports import get_provider, last_run
from tracking.models import (
    AniListConnection,
    AnimeMangaEntry,
    DataTransferJob,
    Rating,
    RecurrentImport,
    WetrakrConnection,
)
from tracking.tasks import dispatch_api_imports, export_user_data, run_manual_import
from tracking.tasks import import_pipeline as pipeline
from tracking.tasks.anilist import anilist_provider
from tracking.tasks.import_commands import ConfirmImportCommand, PrepareImportCommand
from tracking.tasks.providers.anilist import parse_anilist_snapshot
from tracking.tasks.providers.yamtrack import parse_yamtrack_csv
from tracking.tasks.wetrakr import wetrakr_provider

pytestmark = pytest.mark.django_db

URL = '/api/tracking/anilist/'
LIST_URL = '/api/tracking/anime-manga/'


def _node(anilist_id, media_type='ANIME', mal_id=None):
    return {
        'id': anilist_id,
        'idMal': mal_id,
        'type': media_type,
        'format': 'TV' if media_type == 'ANIME' else 'MANGA',
        'status': 'FINISHED',
        'title': {'romaji': f'Title {anilist_id}', 'english': None},
    }


def _media(anilist_id, media_type='ANIME', mal_id=None):
    return store_media(media_fields(_node(anilist_id, media_type, mal_id)))


def _entry(anilist_id, media_type='ANIME', **extra):
    return {
        'mediaId': anilist_id,
        'status': 'CURRENT',
        'score': 85,
        'progress': 3,
        'progressVolumes': 1,
        'updatedAt': 1_700_000_000,
        'startedAt': {'year': 2024, 'month': 2, 'day': None},
        'completedAt': None,
        'media': _node(anilist_id, media_type),
        **extra,
    }


def _snapshot(anime=(), manga=()):
    return {'version': 1, 'viewer': {'id': 7, 'name': 'viewer'}, 'anime': list(anime), 'manga': list(manga)}


@pytest.fixture(autouse=True)
def _configured(settings):
    settings.ANILIST_CLIENT_ID = 'client'
    settings.ANILIST_CLIENT_SECRET = 'secret'
    settings.ANILIST_REDIRECT_URI = ''


@pytest.fixture
def _inline_pipeline(mocker):
    for task in (
        pipeline.run_import_job,
        pipeline.resolve_anilist_ids,
        pipeline.process_media_item,
        pipeline.finish_import_job,
    ):
        mocker.patch.object(task, 'delay', lambda *args, _task=task: _task.apply(args=args))


def _connection(user, **extra):
    fields = {
        'access_token': 'token',
        'access_expires_at': timezone.now() + timedelta(days=300),
        'anilist_user_id': 7,
        'anilist_username': 'viewer',
        **extra,
    }
    return AniListConnection.objects.create(user=user, **fields)


def _run_import(user, source, data_format, content, mode):
    job = DataTransferJob.objects.create(user=user, job_type='import', data_format=data_format, source=source)
    job.input_file.save(f'import.{data_format}', ContentFile(content), save=True)
    PrepareImportCommand(job.id).execute()
    job.refresh_from_db()
    ConfirmImportCommand(job, mode).execute()
    pipeline.run_import_job(job.id)
    job.refresh_from_db()
    assert job.status == 'done', job.error_message
    return job


def _import_snapshot(user, snapshot, mode='update_existing'):
    return _run_import(user, 'anilist', 'json', json.dumps(snapshot).encode(), mode)


def _yamtrack(rows):
    header = 'media_id,source,media_type,score,progress,status,start_date,end_date,created_at,progressed_at'
    return '\n'.join([header, *rows]).encode()


class TestEntryApi:
    def test_status_can_be_added_changed_and_removed(self, auth_client, user, mocker):
        sync = mocker.patch.object(anilist, 'sync_media', side_effect=_media)

        created = auth_client.put(f'{LIST_URL}5/', {'status': 'planning'}, format='json')
        AnimeMangaEntry.objects.update(source_updated_at=timezone.now(), score=7)
        changed = auth_client.put(f'{LIST_URL}5/', {'status': 'current', 'score': 1}, format='json')

        assert (created.status_code, changed.status_code) == (201, 200)
        entry = AnimeMangaEntry.objects.get(user=user)
        assert (entry.status, entry.score, entry.source_updated_at) == ('current', 7, None)
        assert sync.call_count == 1
        assert auth_client.delete(f'{LIST_URL}5/').status_code == 204
        assert auth_client.delete(f'{LIST_URL}5/').status_code == 404

    def test_unknown_status_is_rejected(self, auth_client):
        assert auth_client.put(f'{LIST_URL}5/', {'status': 'watched'}, format='json').status_code == 400

    def test_list_filters_and_sorts(self, auth_client, user):
        for anilist_id, media_type, status, score in (
            (1, 'ANIME', 'current', 5),
            (2, 'ANIME', 'completed', 9),
            (3, 'MANGA', 'current', None),
        ):
            media = _media(anilist_id, media_type)
            AnimeMangaEntry.objects.create(user=user, media=media, status=status, score=score)

        def ids(query):
            return [row['media']['anilist_id'] for row in auth_client.get(f'{LIST_URL}?{query}').data['results']]

        assert ids('media_type=anime&sort=score') == [2, 1]
        assert ids('media_type=anime&sort=score&direction=asc') == [1, 2]
        assert ids('media_type=anime&status=completed') == [2]
        assert ids('search=title 3') == [3]
        assert auth_client.get(f'{LIST_URL}?status=nope').status_code == 400

    def test_other_users_lists_follow_visibility(self, auth_client, user2):
        AnimeMangaEntry.objects.create(user=user2, media=_media(1), status='current')
        user2.account_visibility = 'public'
        user2.save(update_fields=['account_visibility'])
        assert auth_client.get(f'{LIST_URL}?username={user2.username}').data['count'] == 1

        user2.account_visibility = 'private'
        user2.save(update_fields=['account_visibility'])
        assert auth_client.get(f'{LIST_URL}?username={user2.username}').status_code == 403


class TestConnection:
    def test_authorize_callback_and_confirm_once(self, auth_client, user, mocker, django_capture_on_commit_callbacks):
        url = auth_client.post(f'{URL}authorize/').data['authorize_url']
        state = parse_qs(urlparse(url).query)['state'][0]
        tokens = anilist_api.TokenSet('access', '', timezone.now() + timedelta(days=365))
        mocker.patch('tracking.views.anilist.exchange_code', return_value=tokens)
        mocker.patch('tracking.views.anilist.fetch_viewer', return_value={'id': 7, 'name': 'viewer'})

        response = auth_client.get(f'{URL}callback/?code=abc&state={state}')

        assert response.url == '/data?anilist=configure'
        assert AniListConnection.objects.get(user=user).pending is True
        task = mocker.patch('tracking.views.api_imports.run_one_time_import.delay')
        with django_capture_on_commit_callbacks(execute=True):
            confirmed = auth_client.post(
                f'{URL}confirm/', {'frequency': 'once', 'import_mode': 'new_items'}, format='json'
            )
        assert confirmed.status_code == 202
        assert confirmed.data['source'] == 'anilist'
        assert not AniListConnection.objects.exists()
        task.assert_called_once()

    def test_callback_rejects_a_wrong_state(self, auth_client):
        auth_client.post(f'{URL}authorize/')

        response = auth_client.get(f'{URL}callback/?code=abc&state=wrong')

        assert response.url == '/data?anilist=error&reason=invalid_state'

    def test_daily_confirm_settings_sync_and_disconnect(self, auth_client, user):
        _connection(user, pending=True)

        confirmed = auth_client.post(
            f'{URL}confirm/', {'frequency': 'daily', 'run_at': '03:00', 'import_mode': 'new_items'}, format='json'
        )

        assert confirmed.status_code == 202
        assert RecurrentImport.objects.get(user=user).source == 'anilist'
        busy = auth_client.post(f'{URL}sync/', {'import_mode': 'new_items'}, format='json')
        assert busy.data['error_code'] == 'ANILIST_SYNC_BUSY'
        schedules = [{'run_at': '04:00', 'import_mode': 'update_existing'}]
        updated = auth_client.patch(f'{URL}settings/', {'schedules': schedules}, format='json')
        assert [row['run_at'] for row in updated.data['schedules']] == ['04:00']
        assert auth_client.delete(f'{URL}connection/').status_code == 204
        assert not AniListConnection.objects.exists()
        assert not RecurrentImport.objects.exists()

    def test_status_and_missing_configuration(self, auth_client, settings):
        settings.ANILIST_CLIENT_SECRET = ''

        assert auth_client.get(f'{URL}status/').data == {'configured': False, 'connection': None}
        assert auth_client.post(f'{URL}authorize/').data['error_code'] == 'ANILIST_NOT_CONFIGURED'

    def test_expired_token_without_refresh_needs_reconnect(self, user):
        connection = _connection(user, access_expires_at=timezone.now() - timedelta(days=1))

        with pytest.raises(AniListAuthError):
            anilist_provider.refresh(connection.id)

        connection.refresh_from_db()
        assert connection.needs_reconnect is True

    def test_returned_refresh_token_is_used(self, user, mocker):
        connection = _connection(user, refresh_token='refresh', access_expires_at=timezone.now() + timedelta(days=1))
        tokens = anilist_api.TokenSet('new', 'next', timezone.now() + timedelta(days=365))
        mocker.patch('tracking.tasks.anilist.refresh_tokens', return_value=tokens)

        assert anilist_provider.refresh(connection.id).access_token == 'new'


class TestGenericTasks:
    def test_tick_queues_both_sources_and_drops_stale_pending(self, user, user2, mocker):
        now = timezone.now()
        _connection(user)
        WetrakrConnection.objects.create(
            user=user, access_token='a', refresh_token='r', access_expires_at=now, refresh_expires_at=now
        )
        _connection(user2, pending=True)
        AniListConnection.objects.filter(user=user2).update(updated_at=now - timedelta(hours=2))
        for source in ('anilist', 'wetrakr'):
            RecurrentImport.objects.create(
                user=user, source=source, run_at=time(3), import_mode='new_items', next_run_at=now
            )
        task = mocker.patch('tracking.tasks.api_imports.run_scheduled_import.delay')

        assert dispatch_api_imports()['queued'] == 2
        assert task.call_count == 2
        assert not AniListConnection.objects.filter(user=user2).exists()

    def test_tick_skips_connections_that_need_reconnect(self, user):
        _connection(user, needs_reconnect=True)
        RecurrentImport.objects.create(
            user=user, source='anilist', run_at=time(3), import_mode='new_items', next_run_at=timezone.now()
        )

        assert dispatch_api_imports()['queued'] == 0

    def test_providers_are_picked_by_source(self):
        assert get_provider('anilist') is anilist_provider
        assert get_provider('wetrakr') is wetrakr_provider

    @pytest.mark.usefixtures('_inline_pipeline')
    def test_manual_run_imports_the_fetched_snapshot(self, user, mocker):
        connection = _connection(user)
        mocker.patch('tracking.tasks.anilist.fetch_snapshot', return_value=_snapshot(anime=[_entry(1)]))
        job = DataTransferJob.objects.create(
            user=user, job_type='import', data_format='json', source='anilist', import_mode='new_items'
        )

        run_manual_import(connection.id, job.id)

        job.refresh_from_db()
        assert job.status == 'done'
        assert AnimeMangaEntry.objects.get(user=user).progress == 3


class TestLastRun:
    def _job(self, user, status, error='', data_format='json'):
        return DataTransferJob.objects.create(
            user=user, job_type='import', source='anilist', data_format=data_format,
            status=status, error_message=error,
        )

    def test_a_later_successful_run_clears_the_error(self, auth_client, user):
        _connection(user)
        self._job(user, 'failed', 'AniList is down')
        assert auth_client.get(f'{URL}status/').data['connection']['last_run']['error'] == 'AniList is down'

        latest = self._job(user, 'done')

        assert auth_client.get(f'{URL}status/').data['connection']['last_run'] == {'at': latest.created_at, 'error': ''}

    def test_the_error_stays_while_the_next_run_is_in_progress(self, user):
        self._job(user, 'failed', 'AniList is down')
        running = self._job(user, 'processing')

        assert last_run(user.id, 'anilist') == {'at': running.created_at, 'error': 'AniList is down'}

    def test_file_uploads_and_cancelled_runs_set_no_error(self, user):
        self._job(user, 'failed', 'Bad file', data_format='zip')
        assert last_run(user.id, 'anilist') is None

        self._job(user, 'cancelled')

        assert last_run(user.id, 'anilist')['error'] == ''


class TestEntryDates:
    def _import(self, user, mode='update_existing', **fields):
        _import_snapshot(user, _snapshot(anime=[_entry(1, **fields)]), mode)
        return AnimeMangaEntry.objects.get(user=user)

    @pytest.mark.usefixtures('_inline_pipeline')
    def test_anilist_timestamps_are_kept(self, user):
        entry = self._import(user, createdAt=1_600_000_000, updatedAt=1_700_000_000)

        assert (entry.created_at.timestamp(), entry.updated_at.timestamp()) == (1_600_000_000, 1_700_000_000)

    @pytest.mark.usefixtures('_inline_pipeline')
    def test_missing_timestamps_fall_back_to_the_entry_dates(self, user):
        entry = self._import(
            user, createdAt=0, updatedAt=0,
            startedAt={'year': 2020, 'month': 1, 'day': 2}, completedAt={'year': 2020, 'month': 3, 'day': 4},
        )

        assert timezone.localdate(entry.created_at) == date(2020, 1, 2)
        assert timezone.localdate(entry.updated_at) == date(2020, 3, 4)

    @pytest.mark.usefixtures('_inline_pipeline')
    def test_entries_without_any_date_sort_as_the_oldest(self, auth_client, user):
        undated = _entry(2, updatedAt=0, startedAt=None)
        _import_snapshot(user, _snapshot(anime=[_entry(1, updatedAt=1_600_000_000, startedAt=None), undated]))

        response = auth_client.get(f'{LIST_URL}?sort=updated&direction=desc')

        assert [row['media']['anilist_id'] for row in response.data['results']] == [1, 2]
        assert AnimeMangaEntry.objects.get(media__anilist_id=2).updated_at.timestamp() == 1_600_000_000 - 86400

    @pytest.mark.usefixtures('_inline_pipeline')
    @pytest.mark.parametrize(('mode', 'corrected'), [('update_existing', True), ('new_items', False)])
    def test_the_next_sync_corrects_existing_entries(self, user, mode, corrected):
        first = self._import(user, updatedAt=1_700_000_000)
        AnimeMangaEntry.objects.filter(pk=first.pk).update(created_at=timezone.now())

        entry = self._import(user, mode, createdAt=1_600_000_000, updatedAt=1_700_000_000)

        assert (entry.created_at.timestamp() == 1_600_000_000) is corrected


class TestSnapshot:
    def test_fetch_folds_entries_repeated_by_custom_lists(self, mocker):
        def graphql(query, variables, **kwargs):
            if 'Viewer' in query:
                return {'Viewer': {'id': 7, 'name': 'viewer'}}
            entries = [_entry(1)] if variables['type'] == 'ANIME' else []
            return {'MediaListCollection': {'hasNextChunk': False, 'lists': [{'entries': entries}] * 2}}

        mocker.patch.object(anilist, 'graphql', side_effect=graphql)

        snapshot = anilist_api.fetch_snapshot('token')

        assert len(snapshot['anime']) == 1
        assert snapshot['manga'] == []

    def test_report_lists_the_records_of_each_type(self):
        content = json.dumps(_snapshot(anime=[_entry(1), _entry(2)])).encode()

        files = parse_anilist_snapshot(content).report['files']

        assert [(row['file'], row['records_seen']) for row in files] == [('anime', 2), ('manga', 0)]

    @pytest.mark.parametrize(('points', 'score'), [(0, None), (3, 1), (84, 8), (85, 9), (100, 10)])
    def test_scores_and_statuses(self, points, score):
        snapshot = _snapshot(anime=[_entry(1, score=points, status='REPEATING', updatedAt=0)])

        record = parse_anilist_snapshot(json.dumps(snapshot).encode()).records[0]

        assert (record.score, record.status, record.status_at) == (score, 'repeating', None)
        assert record.progress_volumes is None
        assert record.started_on == date(2024, 2, 1)

    @pytest.mark.parametrize(
        ('mode', 'progress', 'remaining'),
        [('new_items', 0, {1, 2, 9}), ('update_existing', 3, {1, 2, 9}), ('mirror_imported_set', 3, {1, 2})],
    )
    @pytest.mark.usefixtures('_inline_pipeline')
    def test_import_modes(self, user, mode, progress, remaining):
        AnimeMangaEntry.objects.create(user=user, media=_media(1), status='planning')
        AnimeMangaEntry.objects.create(user=user, media=_media(9), status='planning')
        Rating.objects.create(user=user, media_type='movie', tmdb_id=50, score=5)

        job = _import_snapshot(user, _snapshot(anime=[_entry(1), _entry(2)]), mode)

        entries = AnimeMangaEntry.objects.filter(user=user)
        assert set(entries.values_list('media__anilist_id', flat=True)) == remaining
        assert entries.get(media__anilist_id=1).progress == progress
        assert Rating.objects.filter(user=user).exists()
        assert job.metadata['report']['summary'] == {'anime': 2, 'manga': 0}


class TestYamtrack:
    def test_rows_map_statuses_and_skip_unsupported_sources(self):
        parsed = parse_yamtrack_csv(
            _yamtrack(
                [
                    '10,mal,anime,7.5,4,In progress,,,2024-01-01,',
                    '11,anilist,manga,,2,Planning,,,2024-01-01,',
                    '12,mangaupdates,manga,,2,Planning,,,2024-01-01,',
                ]
            )
        )

        assert [(record.status, record.score) for record in parsed.unresolved_mal] == [('current', 8)]
        assert [(record.anilist_id, record.status) for record in parsed.records] == [(11, 'planning')]
        assert parsed.collections_present == {'anime', 'manga'}
        assert parsed.report['skipped_unsupported_source'] == 1

    @pytest.mark.usefixtures('_inline_pipeline')
    def test_mal_rows_are_resolved_and_the_newest_wins(self, user, mocker):
        _media(100, mal_id=10)
        for anilist_id in (101, 102):
            _media(anilist_id, mal_id=30)
        AnimeMangaEntry.objects.create(user=user, media=_media(101, mal_id=30), status='current')
        resolve = mocker.patch.object(anilist, 'resolve_mal_ids', return_value={})
        rows = [
            '10,mal,anime,,9,Completed,,,2024-02-01,',
            '10,mal,anime,,1,In progress,,,2024-01-01,',
            '20,mal,anime,,1,Planning,,,2024-01-01,',
            '30,mal,anime,,1,Planning,,,2024-01-01,',
        ]

        job = _run_import(user, 'yamtrack', 'csv', _yamtrack(rows), 'mirror_imported_set')

        resolve.assert_called_once_with('anime', [10, 20, 30])
        report = job.metadata['report']
        assert (report['unresolved_mal_id'], report['ambiguous_mal_id']) == (1, 1)
        entries = dict(AnimeMangaEntry.objects.values_list('media__anilist_id', 'progress'))
        assert entries == {100: 9}

    @pytest.mark.usefixtures('_inline_pipeline')
    def test_a_mal_id_shared_with_an_unstored_title_is_ambiguous(self, user, mocker):
        _media(100, mal_id=10)

        def resolve(media_type, mal_ids):
            _media(101, mal_id=10)

        mocker.patch.object(anilist, 'resolve_mal_ids', side_effect=resolve)

        job = _run_import(user, 'yamtrack', 'csv', _yamtrack(['10,mal,anime,,1,Planning,,,2024-01-01,']), 'new_items')

        assert job.metadata['report']['ambiguous_mal_id'] == 1
        assert not AnimeMangaEntry.objects.exists()

    @pytest.mark.usefixtures('_inline_pipeline')
    def test_unstored_titles_are_fetched_in_one_batch(self, user, mocker):
        def sync_many(anilist_ids):
            for anilist_id in anilist_ids:
                _media(anilist_id)

        batch = mocker.patch.object(anilist, 'sync_many', side_effect=sync_many)
        single = mocker.patch.object(anilist, 'sync_media')
        rows = [f'{anilist_id},anilist,anime,,1,Planning,,,2024-01-01,' for anilist_id in (2, 1)]

        _run_import(user, 'yamtrack', 'csv', _yamtrack(rows), 'new_items')

        batch.assert_called_once_with([1, 2])
        single.assert_not_called()
        assert AnimeMangaEntry.objects.count() == 2

    @pytest.mark.usefixtures('_inline_pipeline')
    def test_mirroring_a_file_without_manga_empties_the_manga_list(self, user):
        _media(1)
        AnimeMangaEntry.objects.create(user=user, media=_media(2, 'MANGA'), status='planning')

        _run_import(user, 'yamtrack', 'csv', _yamtrack(['1,anilist,anime,,1,Planning,,,2024-01-01,']), 'mirror_imported_set')

        assert list(AnimeMangaEntry.objects.values_list('media__anilist_id', flat=True)) == [1]


@pytest.mark.usefixtures('_inline_pipeline')
def test_backup_round_trip(user, user2):
    AnimeMangaEntry.objects.create(
        user=user,
        media=_media(1, 'MANGA'),
        status='paused',
        progress=4,
        progress_volumes=2,
        score=6,
        started_on=date(2024, 1, 2),
    )
    export = DataTransferJob.objects.create(user=user, job_type='export', data_format='zip')
    stamps = {'created_at': timezone.now() - timedelta(days=30), 'updated_at': timezone.now() - timedelta(days=10)}
    AnimeMangaEntry.objects.filter(user=user).update(**stamps)
    export_user_data(export.id)
    export.refresh_from_db()
    with export.output_file.open('rb') as handle:
        content = handle.read()
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        assert json.loads(archive.read('anime_manga.json'))[0]['anilist_id'] == 1

    _run_import(user2, 'arxmedia', 'zip', content, 'new_items')

    entry = AnimeMangaEntry.objects.get(user=user2)
    assert (entry.created_at, entry.updated_at) == (stamps['created_at'], stamps['updated_at'])
    assert (entry.status, entry.progress, entry.progress_volumes, entry.score, entry.started_on) == (
        'paused', 4, 2, 6, date(2024, 1, 2),
    )
