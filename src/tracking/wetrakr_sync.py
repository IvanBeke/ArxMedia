"""WeTrakr API sync logic: change detection, run planning, token refresh and sending user changes."""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial

from django.db import transaction
from django.utils import timezone

from .api_imports import compute_next_run, resolve_pending
from .import_metadata import _parse_watched_at
from .models import RecurrentImport, WetrakrConnection, WetrakrFailedSend
from .wetrakr_api import (
    FAVORITES,
    LISTS,
    RATINGS,
    SYNC_GROUPS,
    TRACKING,
    WetrakrAuthError,
    WetrakrClient,
    iso_timestamp,
    refresh_tokens,
)

logger = logging.getLogger(__name__)

__all__ = [
    'SyncPlan',
    'activity_stamps',
    'compute_next_run',
    'plan_sync',
    'refresh_connection_tokens',
    'resolve_pending',
    'retry_failed_sends',
    'retry_send',
    'send_to_wetrakr',
]

REFRESH_MARGIN = timedelta(days=1)
FROM_DATE_OVERLAP = timedelta(seconds=60)
ACTIVITY_SECTIONS = ('movies', 'shows', 'episodes')
TRACKING_STAMP_FIELDS = (
    'last_tracking_watching_at',
    'last_tracking_waiting_at',
    'last_tracking_planning_at',
    'last_tracking_watched_at',
    'last_tracking_dropped_at',
    'last_tracking_paused_at',
    'last_tracking_hold_at',
)


@dataclass(frozen=True)
class SyncPlan:
    groups: tuple[str, ...]
    from_dates: dict[str, datetime | None] = field(default_factory=dict)
    stamps: dict = field(default_factory=dict)


def _newest(values) -> str | None:
    parsed = [(_parse_watched_at(value), value) for value in values if isinstance(value, str) and value]
    parsed = [(moment, value) for moment, value in parsed if moment is not None]
    return max(parsed, key=lambda pair: pair[0])[1] if parsed else None


def activity_stamps(activities: dict) -> dict:
    """Per-group change stamps taken from GET /sync/last_activities."""

    def section(name: str) -> dict:
        value = activities.get(name)
        return value if isinstance(value, dict) else {}

    def overall(name: str) -> str | None:
        data = section(name)
        return _newest([data.get('all'), data.get('last_updated_at')])

    return {
        'groups': {
            TRACKING: _newest(section(name).get(key) for name in ACTIVITY_SECTIONS for key in TRACKING_STAMP_FIELDS),
            RATINGS: overall(RATINGS),
            FAVORITES: overall(FAVORITES),
            LISTS: overall(LISTS),
        },
    }


def _moved(current: str | None, committed: str | None) -> bool:
    if not current:
        return False
    if not committed:
        return True
    current_at, committed_at = _parse_watched_at(current), _parse_watched_at(committed)
    if current_at is None or committed_at is None:
        return True
    return current_at > committed_at


def plan_sync(schedule: RecurrentImport, activities: dict) -> SyncPlan:
    """The groups that moved on WeTrakr since the last applied run; everything when there is none yet."""
    current = activity_stamps(activities)
    committed = (schedule.sync_state or {}).get('groups')
    if not committed:
        return SyncPlan(groups=SYNC_GROUPS, stamps=current)
    moved = [group for group in SYNC_GROUPS if _moved(current['groups'].get(group), committed.get(group))]
    from_dates = {}
    for group in moved:
        # Favorite order is the row position, so favorites are always read whole.
        stamp = _parse_watched_at(committed.get(group)) if group != FAVORITES and committed.get(group) else None
        from_dates[group] = stamp - FROM_DATE_OVERLAP if stamp else None
    return SyncPlan(groups=tuple(moved), from_dates=from_dates, stamps=current)


def refresh_connection_tokens(connection_id: int, *, stale_access_token: str | None = None) -> WetrakrConnection:
    """Refresh the tokens if needed; a rejected refresh marks the connection for renewal."""
    try:
        return _refresh_locked(connection_id, stale_access_token)
    except WetrakrAuthError:
        # Outside the locked transaction, which the error rolls back.
        WetrakrConnection.objects.filter(id=connection_id).update(needs_reconnect=True)
        raise


def _refresh_locked(connection_id: int, stale_access_token: str | None) -> WetrakrConnection:
    """Refresh under a row lock, because refresh tokens rotate and a second refresh would burn them.

    Skips the call when the access token is still fresh, or when another run already replaced
    `stale_access_token`.
    """
    with transaction.atomic():
        connection = WetrakrConnection.objects.select_for_update().get(id=connection_id)
        replaced = stale_access_token is not None and connection.access_token != stale_access_token
        fresh = stale_access_token is None and connection.access_expires_at - timezone.now() > REFRESH_MARGIN
        if replaced or fresh:
            return connection
        tokens = refresh_tokens(connection.refresh_token)
        connection.access_token = tokens.access_token
        connection.refresh_token = tokens.refresh_token
        connection.access_expires_at = tokens.access_expires_at
        connection.refresh_expires_at = tokens.refresh_expires_at
        connection.save(
            update_fields=['access_token', 'refresh_token', 'access_expires_at', 'refresh_expires_at', 'updated_at']
        )
        return connection


def send_to_wetrakr(user, action: str, media_type: str, tmdb_id: int, *args) -> None:
    """Once the request commits, send a user's change if their connection is two-way.

    `action` names the `WetrakrClient` method that takes `(media_type, tmdb_id, *args)`.
    """
    connection = WetrakrConnection.objects.filter(user=user, pending=False, two_way_sync=True).first()
    if connection:
        transaction.on_commit(partial(_deliver, connection, action, media_type, tmdb_id, list(args)))


def _call(connection: WetrakrConnection, action: str, media_type: str, tmdb_id: int, args: list) -> None:
    def send(access_token: str) -> None:
        getattr(WetrakrClient(access_token), action)(media_type, tmdb_id, *args)

    try:
        access_token = refresh_connection_tokens(connection.id).access_token
        try:
            send(access_token)
        except WetrakrAuthError:
            # A refused token is renewed once; after revoked access the renewal fails too.
            send(refresh_connection_tokens(connection.id, stale_access_token=access_token).access_token)
    except WetrakrAuthError:
        connection.refresh_from_db(fields=['needs_reconnect'])
        raise


def _deliver(connection, action: str, media_type: str, tmdb_id: int, args: list) -> None:
    attempts, error = 0, ''
    if not connection.needs_reconnect:
        try:
            _call(connection, action, media_type, tmdb_id, args)
            return
        except Exception as exc:
            logger.warning('Could not send %s %s to WeTrakr: %s', media_type, tmdb_id, exc)
            attempts, error = 0 if connection.needs_reconnect else 1, str(exc)
    connection.failed_sends.create(
        action=action, media_type=media_type, tmdb_id=tmdb_id,
        args=json.loads(json.dumps(args, default=iso_timestamp)),
        attempts=attempts, last_error=error,
    )


def retry_send(entry: WetrakrFailedSend) -> bool:
    """One more attempt at a logged change; True when it arrived and left the log."""
    try:
        _call(entry.connection, entry.action, entry.media_type, entry.tmdb_id, entry.args)
    except Exception as exc:
        if not entry.connection.needs_reconnect:
            entry.attempts += 1
        entry.last_error = str(exc)
        entry.save(update_fields=['attempts', 'last_error'])
        return False
    entry.delete()
    return True


def retry_failed_sends() -> None:
    """Retry the waiting changes, oldest first."""
    entries = WetrakrFailedSend.objects.filter(
        attempts__lt=WetrakrFailedSend.MAX_ATTEMPTS, connection__needs_reconnect=False,
    ).select_related('connection')
    for entry in entries:
        retry_send(entry)
