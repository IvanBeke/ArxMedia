"""WeTrakr API sync logic: change detection, run planning and token refresh."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from .api_imports import compute_next_run, resolve_pending
from .import_metadata import _parse_watched_at
from .models import RecurrentImport, WetrakrConnection
from .wetrakr_api import (
    FAVORITES,
    LISTS,
    RATINGS,
    SYNC_GROUPS,
    TRACKING,
    refresh_tokens,
)

__all__ = [
    'SyncPlan',
    'activity_stamps',
    'compute_next_run',
    'plan_sync',
    'refresh_connection_tokens',
    'resolve_pending',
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
