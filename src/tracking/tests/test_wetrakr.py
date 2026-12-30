import json
from datetime import UTC, datetime, time, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from django.core.files.base import ContentFile
from django.utils import timezone

from media.tests.factories import MovieFactory
from tracking.api_imports import has_active_job, last_run
from tracking.fields import decrypt_text, encrypt_text
from tracking.import_engine import apply_imported_lists, apply_item_records, delete_missing_rows
from tracking.models import (
    CustomList,
    DataTransferJob,
    RecurrentImport,
    UserMediaStatus,
    WatchEntry,
    WetrakrConnection,
)
from tracking.tasks import dispatch_api_imports, run_manual_import, run_one_time_import, run_scheduled_import
from tracking.tasks import import_pipeline as pipeline
from tracking.tasks import wetrakr as tasks
from tracking.tasks.import_commands import ConfirmImportCommand, PrepareImportCommand
from tracking.tasks.providers.wetrakr_api import parse_wetrakr_api_snapshot
from tracking.wetrakr_api import FAVORITES, RATINGS, SYNC_GROUPS, TRACKING, TokenSet, WetrakrAuthError, WetrakrError
from tracking.wetrakr_sync import compute_next_run, plan_sync, resolve_pending

pytestmark = pytest.mark.django_db

URL = '/api/tracking/wetrakr/'


def _tokens(name='new'):
    expires = timezone.now() + timedelta(days=7)
    return TokenSet(f'{name}-access', f'{name}-refresh', expires, expires + timedelta(days=170))


def _connection(user, **fields):
    tokens = _tokens('stored')
    values = {
        'access_token': tokens.access_token,
        'refresh_token': tokens.refresh_token,
        'access_expires_at': tokens.access_expires_at,
        'refresh_expires_at': tokens.refresh_expires_at,
        **fields,
    }
    return WetrakrConnection.objects.create(user=user, **values)


def _schedule(user, run_at=time(6), **fields):
    return RecurrentImport.objects.create(user=user, source='wetrakr', run_at=run_at, **fields)


@pytest.fixture(autouse=True)
def configured(settings):
    settings.WETRAKR_CLIENT_ID = 'client-id'


@pytest.fixture
def wetrakr(mocker):
    """Fakes every call that would leave the process."""
    fake = mocker.Mock()
    fake.client.return_value.last_activities.return_value = {}
    fake.fetch.return_value = {'version': 1, 'groups': []}
    mocker.patch.object(tasks, 'WetrakrClient', fake.client)
    mocker.patch.object(tasks, 'fetch_snapshot', fake.fetch)
    mocker.patch.object(tasks, 'revoke_tokens', fake.revoke)
    mocker.patch.object(tasks.run_import_job, 'delay', fake.apply)
    mocker.patch('tracking.views.wetrakr.revoke_tokens', fake.revoke)
    mocker.patch('tracking.views.wetrakr.exchange_code', fake.exchange)
    mocker.patch('tracking.wetrakr_sync.refresh_tokens', fake.refresh)
    fake.exchange.return_value = _tokens()
    fake.refresh.return_value = _tokens('refreshed')
    return fake


@pytest.fixture
def queued(mocker):
    return {
        task.name: mocker.patch.object(task, 'delay')
        for task in (run_scheduled_import, run_manual_import, run_one_time_import)
    }


def _callback(client, **overrides):
    authorize_url = client.post(f'{URL}authorize/').data['authorize_url']
    state = parse_qs(urlparse(authorize_url).query)['state'][0]
    return client.get(f'{URL}callback/', {'code': 'abc', 'state': state, **overrides})


class TestConnect:
    def test_callback_holds_the_connection_until_confirmed(self, auth_client, user, wetrakr):
        response = _callback(auth_client)

        assert response['Location'] == '/data?wetrakr=configure'
        assert WetrakrConnection.objects.get(user=user).pending
        assert not RecurrentImport.objects.exists()

    def test_callback_rejects_a_foreign_state(self, auth_client, wetrakr):
        response = _callback(auth_client, state='forged')

        assert response['Location'] == '/data?wetrakr=error&reason=invalid_state'
        assert not WetrakrConnection.objects.exists()

    def test_reconnect_restarts_every_time_with_a_full_read(
        self, auth_client, user, wetrakr, queued, django_capture_on_commit_callbacks
    ):
        _connection(user, needs_reconnect=True)
        schedule = _schedule(user, sync_state={'groups': {TRACKING: '2026-01-01T00:00:00Z'}})

        with django_capture_on_commit_callbacks(execute=True):
            response = _callback(auth_client)

        schedule.refresh_from_db()
        assert response['Location'] == '/data?wetrakr=connected'
        assert not WetrakrConnection.objects.get(user=user).needs_reconnect
        assert schedule.sync_state == {}
        queued['tracking.run_scheduled_import'].assert_called_once_with(schedule.id)

    def test_confirm_daily_creates_the_first_time_and_its_job(
        self, auth_client, user, queued, django_capture_on_commit_callbacks
    ):
        _connection(user, pending=True)

        with django_capture_on_commit_callbacks(execute=True):
            response = auth_client.post(
                f'{URL}confirm/', {'frequency': 'daily', 'run_at': '15:00', 'import_mode': 'new_items'}, format='json'
            )

        schedule = RecurrentImport.objects.get(user=user)
        assert response.status_code == 202
        assert (schedule.run_at, schedule.import_mode) == (time(15), 'new_items')
        assert schedule.next_run_at > timezone.now()
        assert not WetrakrConnection.objects.get(user=user).pending
        queued['tracking.run_scheduled_import'].assert_called_once_with(schedule.id, response.data['id'])

    def test_confirm_once_keeps_no_access(self, auth_client, user, queued, django_capture_on_commit_callbacks):
        _connection(user, pending=True)

        with django_capture_on_commit_callbacks(execute=True):
            response = auth_client.post(
                f'{URL}confirm/', {'frequency': 'once', 'import_mode': 'update_existing'}, format='json'
            )

        job_id, access, *_ = queued['tracking.run_one_time_import'].call_args.args
        assert response.status_code == 202
        assert (job_id, decrypt_text(access)) == (response.data['id'], 'stored-access')
        assert not WetrakrConnection.objects.exists()
        assert not RecurrentImport.objects.exists()

    def test_confirm_daily_requires_a_time(self, auth_client, user):
        _connection(user, pending=True)

        response = auth_client.post(f'{URL}confirm/', {'frequency': 'daily', 'import_mode': 'new_items'}, format='json')

        assert response.status_code == 400

    def test_disconnect_revokes_and_removes_the_times(self, auth_client, user, wetrakr):
        _connection(user)
        _schedule(user)

        response = auth_client.delete(f'{URL}connection/')

        assert response.status_code == 204
        wetrakr.revoke.assert_called_once_with('stored-access', 'stored-refresh')
        assert not WetrakrConnection.objects.exists()
        assert not RecurrentImport.objects.exists()


class TestSettings:
    def _patch(self, client, *schedules):
        return client.patch(f'{URL}settings/', {'schedules': list(schedules)}, format='json')

    def test_add_change_and_remove_times(self, auth_client, user):
        _connection(user)
        kept = _schedule(user, time(6), sync_state={'groups': {}})
        _schedule(user, time(9))

        response = self._patch(
            auth_client,
            {'id': kept.id, 'run_at': '07:00', 'import_mode': 'new_items'},
            {'run_at': '22:00', 'import_mode': 'mirror_imported_set'},
        )

        assert response.status_code == 200
        assert [row['run_at'] for row in response.data['schedules']] == ['07:00', '22:00']
        kept.refresh_from_db()
        assert (kept.run_at, kept.import_mode, kept.sync_state) == (time(7), 'new_items', {'groups': {}})

    @pytest.mark.parametrize(
        'schedules',
        [[], [{'run_at': '06:00', 'import_mode': 'new_items'}, {'run_at': '06:00', 'import_mode': 'update_existing'}]],
        ids=['none', 'duplicate'],
    )
    def test_rejects_invalid_times(self, auth_client, user, schedules):
        _connection(user)
        _schedule(user)

        response = self._patch(auth_client, *schedules)

        assert response.status_code == 400
        assert RecurrentImport.objects.count() == 1


class TestSyncNow:
    def test_queues_a_job_with_the_chosen_mode(self, auth_client, user, queued, django_capture_on_commit_callbacks):
        connection = _connection(user)

        with django_capture_on_commit_callbacks(execute=True):
            response = auth_client.post(f'{URL}sync/', {'import_mode': 'new_items'}, format='json')

        assert response.status_code == 202
        assert response.data['import_mode'] == 'new_items'
        queued['tracking.run_manual_import'].assert_called_once_with(connection.id, response.data['id'])

    def test_refused_while_another_import_runs(self, auth_client, user):
        _connection(user)
        tasks.create_job(user, 'new_items')

        response = auth_client.post(f'{URL}sync/', {'import_mode': 'new_items'}, format='json')

        assert response.status_code == 409

    def test_unconfirmed_zip_upload_does_not_block(self, user):
        DataTransferJob.objects.create(
            user=user, job_type='import', source='wetrakr', data_format='zip', status='awaiting_confirmation'
        )

        assert not has_active_job(user, 'wetrakr')


class TestRuns:
    def test_tick_queues_only_due_times_of_usable_connections(self, user, user2, queued):
        past, future = timezone.now() - timedelta(minutes=1), timezone.now() + timedelta(hours=1)
        _connection(user)
        due = _schedule(user, time(6), next_run_at=past)
        _schedule(user, time(7), next_run_at=future)
        _connection(user2, needs_reconnect=True)
        _schedule(user2, next_run_at=past)

        assert dispatch_api_imports()['queued'] == 1

        queued['tracking.run_scheduled_import'].assert_called_once_with(due.id)

    def test_tick_drops_connections_left_unconfirmed(self, user, wetrakr):
        connection = _connection(user, pending=True)
        WetrakrConnection.objects.filter(id=connection.id).update(updated_at=timezone.now() - timedelta(hours=2))

        dispatch_api_imports()

        assert not WetrakrConnection.objects.exists()
        wetrakr.revoke.assert_called_once()

    def test_scheduled_run_starts_a_job_and_holds_its_stamps(self, user, wetrakr):
        _connection(user)
        wetrakr.client.return_value.last_activities.return_value = {'ratings': {'all': '2026-02-01T00:00:00Z'}}
        schedule = _schedule(user)

        run_scheduled_import(schedule.id)

        schedule.refresh_from_db()
        assert schedule.last_job.status == 'processing'
        assert schedule.pending_sync_state['stamps']['groups'][RATINGS] == '2026-02-01T00:00:00Z'
        assert schedule.sync_state == {}
        wetrakr.apply.assert_called_once_with(schedule.last_job_id)

    def test_mirror_reads_everything_without_checking_activity(self, user, wetrakr):
        _connection(user)
        schedule = _schedule(user, import_mode='mirror_imported_set')

        run_scheduled_import(schedule.id)

        wetrakr.client.return_value.last_activities.assert_not_called()
        assert wetrakr.fetch.call_args.args[1] == SYNC_GROUPS

    def test_failed_fetch_is_reported_on_the_job(self, user, wetrakr):
        _connection(user)
        schedule = _schedule(user)
        job = tasks.create_job(user, schedule.import_mode)
        wetrakr.fetch.side_effect = WetrakrError('WeTrakr is down')

        run_scheduled_import(schedule.id, job.id)

        job.refresh_from_db()
        assert (job.status, job.error_message) == ('failed', 'WeTrakr is down')
        assert last_run(user.id, 'wetrakr')['error'] == 'WeTrakr is down'

    def test_fetch_failing_before_there_is_a_job_still_leaves_one(self, user, wetrakr):
        _connection(user)
        wetrakr.fetch.side_effect = WetrakrError('WeTrakr is down')

        run_scheduled_import(_schedule(user).id)

        job = DataTransferJob.objects.get(user=user)
        assert (job.status, job.error_message) == ('failed', 'WeTrakr is down')

    def test_token_rejected_twice_asks_to_reconnect(self, user, wetrakr):
        _connection(user)
        wetrakr.fetch.side_effect = WetrakrAuthError('rejected')

        run_scheduled_import(_schedule(user).id)

        assert WetrakrConnection.objects.get(user=user).needs_reconnect
        assert wetrakr.fetch.call_count == 2

    def test_token_rejected_once_is_refreshed(self, user, wetrakr):
        _connection(user)
        wetrakr.fetch.side_effect = [WetrakrAuthError('expired'), {'version': 1, 'groups': []}]

        run_scheduled_import(_schedule(user).id)

        connection = WetrakrConnection.objects.get(user=user)
        assert (connection.access_token, connection.needs_reconnect) == ('refreshed-access', False)

    def test_sync_now_leaves_the_times_untouched(self, user, wetrakr):
        connection = _connection(user)
        schedule = _schedule(user, sync_state={'groups': {}})
        job = tasks.create_job(user, 'update_existing')

        assert run_manual_import(connection.id, job.id) == {'status': 'processing'}

        schedule.refresh_from_db()
        assert (schedule.sync_state, schedule.last_job) == ({'groups': {}}, None)

    @pytest.mark.parametrize('error', [None, WetrakrError('WeTrakr is down')], ids=['ok', 'failed'])
    def test_one_time_run_always_revokes_the_token(self, user, wetrakr, error):
        job = tasks.create_job(user, 'update_existing')
        wetrakr.fetch.side_effect = error

        result = run_one_time_import(job.id, encrypt_text('access'), encrypt_text('refresh'))

        assert result['status'] == ('failed' if error else 'processing')
        wetrakr.revoke.assert_called_once_with('access', 'refresh')


class TestIncremental:
    STAMP = '2026-02-01T12:00:00Z'

    def test_first_run_reads_everything(self, user):
        plan = plan_sync(_schedule(user), {})

        assert (plan.groups, plan.from_dates) == (SYNC_GROUPS, {})

    def test_reads_only_moved_groups_with_an_overlap(self, user):
        old = '2026-01-01T00:00:00Z'
        schedule = _schedule(user, sync_state={'groups': {TRACKING: self.STAMP, RATINGS: old, FAVORITES: old}})
        activities = {
            'movies': {'last_tracking_watched_at': self.STAMP},
            'ratings': {'all': self.STAMP},
            'favorites': {'all': self.STAMP},
        }

        plan = plan_sync(schedule, activities)

        assert plan.groups == (RATINGS, FAVORITES)
        assert plan.from_dates == {RATINGS: datetime(2025, 12, 31, 23, 59, tzinfo=UTC), FAVORITES: None}

    @pytest.mark.parametrize(('status', 'committed'), [('done', 'new'), ('failed', 'old'), ('cancelled', 'old')])
    def test_stamps_are_kept_only_when_the_job_succeeds(self, user, status, committed):
        job = tasks.create_job(user, 'update_existing')
        job.status = status
        job.save()
        schedule = _schedule(user, last_job=job, sync_state={'v': 'old'}, pending_sync_state={'stamps': {'v': 'new'}})

        assert resolve_pending(schedule)

        schedule.refresh_from_db()
        assert (schedule.sync_state, schedule.pending_sync_state) == ({'v': committed}, {})

    def test_next_run_is_the_following_occurrence(self):
        now = timezone.make_aware(datetime(2026, 3, 10, 12, 0))

        assert compute_next_run(time(15), now) == timezone.make_aware(datetime(2026, 3, 10, 15, 0))
        assert compute_next_run(time(12), now) == timezone.make_aware(datetime(2026, 3, 11, 12, 0))


class TestImportBehaviour:
    def _status(self, status):
        return [{'kind': 'status', 'status': status, 'status_at': '2026-01-01T10:00:00+00:00'}]

    def _watched_show(self, user):
        WatchEntry.objects.create(user=user, media_type='episode', tmdb_id=1, season_number=1, episode_number=1)

    @pytest.mark.parametrize('status', ['watching', 'watched', 'plan_to_watch'])
    def test_status_of_a_watched_show_comes_from_its_history(self, user, status):
        self._watched_show(user)
        before = UserMediaStatus.objects.values('status', 'last_watched_at').get()

        assert apply_item_records(user, 'tv', 1, self._status(status), 'update_existing') == 0
        assert UserMediaStatus.objects.values('status', 'last_watched_at').get() == before

    def test_repeating_a_dropped_show_changes_nothing(self, user):
        self._watched_show(user)

        assert apply_item_records(user, 'tv', 1, self._status('dropped'), 'update_existing') == 1
        assert apply_item_records(user, 'tv', 1, self._status('dropped'), 'update_existing') == 0

    def test_show_without_history_takes_the_imported_status(self, user):
        assert apply_item_records(user, 'tv', 1, self._status('plan_to_watch'), 'update_existing') == 1

    def test_mirror_keeps_the_copy_of_a_locked_list(self, user):
        CustomList.objects.create(user=user, name='Locked One')
        CustomList.objects.create(user=user, name='Gone')
        snapshot = {'version': 1, 'groups': ['lists'], 'lists': [{'id': 1, 'name': 'Locked one', 'locked': True}]}
        parsed = parse_wetrakr_api_snapshot(json.dumps(snapshot).encode())

        apply_imported_lists(user, parsed, 'mirror_imported_set')
        delete_missing_rows(user, parsed)

        assert list(CustomList.objects.values_list('name', flat=True)) == ['Locked One']


def test_an_import_saves_wetrakr_ids_for_links(user, mocker):
    for task in (tasks.run_import_job, pipeline.process_media_item, pipeline.finish_import_job):
        mocker.patch.object(task, 'delay', lambda *args, _task=task: _task.apply(args=args))
    movie = MovieFactory(external_ids={'imdb_id': 'tt1'})
    snapshot = {'version': 1, 'groups': ['tracking'], 'plays': [
        {'target': 'movies', 'id': 483, 'ids': {'tmdb': movie.tmdb_id}, 'watched_at': '2026-01-02T03:04:05.000Z'},
    ]}
    job = DataTransferJob.objects.create(user=user, job_type='import', data_format='json', source='wetrakr')
    job.input_file.save('import.json', ContentFile(json.dumps(snapshot).encode()), save=True)

    PrepareImportCommand(job.id).execute()
    job.refresh_from_db()
    ConfirmImportCommand(job, 'update_existing').execute()
    pipeline.run_import_job(job.id)

    movie.refresh_from_db()
    assert movie.external_ids == {'imdb_id': 'tt1', 'wetrakr_id': 483}
