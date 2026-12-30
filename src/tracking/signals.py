import threading
from contextlib import contextmanager

from django.contrib.auth import get_user_model
from django.db.models.signals import post_delete, post_save, pre_delete
from django.dispatch import receiver
from django.utils import timezone

from .choices import MediaType, TvShowStatus, WatchEntryMediaType, WetrakrAction
from .models import UserMediaStatus, WatchEntry
from .status_sync import refresh_movie_status, refresh_show_status
from .wetrakr_sync import send_to_wetrakr

_deleting_user_ids: set[int] = set()
_suppress_state = threading.local()


@contextmanager
def suppress_watch_entry_delete_signals():
    """Skip per-row delete handling; the caller refreshes status once afterwards."""
    previous = getattr(_suppress_state, 'active', False)
    _suppress_state.active = True
    try:
        yield
    finally:
        _suppress_state.active = previous


@receiver(pre_delete, sender=get_user_model(), dispatch_uid='tracking_user_pre_delete_mark')
def mark_user_as_deleting(sender, instance, **kwargs):
    _deleting_user_ids.add(instance.id)


@receiver(post_delete, sender=get_user_model(), dispatch_uid='tracking_user_post_delete_unmark')
def unmark_user_as_deleting(sender, instance, **kwargs):
    _deleting_user_ids.discard(instance.id)


def _send_play(entry, action: str, *values) -> None:
    media_type = MediaType.MOVIE if entry.media_type == WatchEntryMediaType.MOVIE else MediaType.TV
    send_to_wetrakr(entry.user_id, action, media_type, entry.tmdb_id, *values)


# Connected before `send_saved_play`: WeTrakr has to lose the drop before it receives the play.
@receiver(post_save, sender=WatchEntry, dispatch_uid='tracking_watchentry_post_save_sync_status')
def sync_media_status_on_save(sender, instance, **kwargs):
    if instance.media_type == WatchEntryMediaType.MOVIE:
        watched_at = instance.watched_at
        status, _created = UserMediaStatus.objects.update_or_create(
            user_id=instance.user_id,
            media_type=MediaType.MOVIE,
            tmdb_id=instance.tmdb_id,
            defaults={
                'status': TvShowStatus.WATCHED,
                'completed_at': watched_at,
                'last_watched_at': watched_at,
                'status_changed_at': watched_at or timezone.now(),
                'progress_percent': 100,
            },
        )
        if status.dropped_at:
            UserMediaStatus.objects.filter(pk=status.pk).update(dropped_at=None)
            send_to_wetrakr(instance.user_id, WetrakrAction.REMOVE_DROPPED, MediaType.MOVIE, instance.tmdb_id)
    if instance.media_type == WatchEntryMediaType.EPISODE:
        before_status, new_status = refresh_show_status(instance.user_id, instance.tmdb_id)
        if before_status == TvShowStatus.DROPPED and new_status != TvShowStatus.DROPPED:
            send_to_wetrakr(instance.user_id, WetrakrAction.REMOVE_DROPPED, MediaType.TV, instance.tmdb_id)


@receiver(post_save, sender=WatchEntry, dispatch_uid='tracking_watchentry_post_save_wetrakr')
def send_saved_play(sender, instance, created, **kwargs):
    play = (instance.season_number, instance.episode_number)
    if created:
        _send_play(instance, WetrakrAction.ADD_PLAYS, [(*play, instance.watched_at)])
    else:
        previous = getattr(instance, 'saved_watched_at', instance.watched_at)
        if previous != instance.watched_at:
            _send_play(instance, WetrakrAction.MOVE_PLAY, *play, previous, instance.watched_at)
    instance.saved_watched_at = instance.watched_at


@receiver(post_delete, sender=WatchEntry, dispatch_uid='tracking_watchentry_post_delete_sync_status')
def sync_media_status_on_delete(sender, instance, **kwargs):
    if instance.user_id in _deleting_user_ids or getattr(_suppress_state, 'active', False):
        return

    _send_play(instance, WetrakrAction.REMOVE_PLAYS, [(instance.season_number, instance.episode_number, instance.watched_at)])
    if instance.media_type == WatchEntryMediaType.MOVIE:
        media_type, refresh = MediaType.MOVIE, refresh_movie_status
    else:
        media_type, refresh = MediaType.TV, refresh_show_status
    before_status, new_status = refresh(instance.user_id, instance.tmdb_id)
    if before_status == TvShowStatus.DROPPED and new_status != TvShowStatus.DROPPED:
        send_to_wetrakr(instance.user_id, WetrakrAction.REMOVE_DROPPED, media_type, instance.tmdb_id)
