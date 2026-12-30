import os

from django.contrib.auth import get_user_model
from django.db import transaction
from django.urls import reverse
from django.utils.translation import gettext as _
from rest_framework import serializers

from media.serializers import AniListMediaSerializer

from .api_imports import last_run, schedules_for
from .choices import (
    AnimeMangaStatus,
    ApiImportFrequency,
    DataImportMode,
    DataTransferSource,
    MediaType,
    WatchEntryMediaType,
)
from .models import (
    AniListConnection,
    AnimeMangaEntry,
    CustomList,
    DataTransferJob,
    ListCollaborator,
    ListItem,
    Rating,
    RecurrentImport,
    Review,
    UserMediaStatus,
    WatchEntry,
    WetrakrConnection,
    WetrakrFailedSend,
)


class AnimeMangaEntrySerializer(serializers.ModelSerializer):
    media = AniListMediaSerializer(read_only=True)

    class Meta:
        model = AnimeMangaEntry
        fields = [
            'media', 'status', 'progress', 'progress_volumes', 'score', 'started_on', 'completed_on',
            'updated_at',
        ]
        read_only_fields = fields


class AnimeMangaStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=AnimeMangaStatus.choices)


class MediaCardSerializer(serializers.ModelSerializer):
    title = serializers.SerializerMethodField()
    poster_path = serializers.SerializerMethodField()
    poster_url = serializers.SerializerMethodField()
    vote_average = serializers.SerializerMethodField()
    release_date = serializers.SerializerMethodField()

    def _get_media(self, obj):
        media_cache = getattr(self, '_media_cache', None)
        if media_cache is None:
            media_cache = {}
            self._media_cache = media_cache

        media_type = getattr(obj, 'media_type', None)
        cache_key = (media_type, obj.tmdb_id)
        if cache_key in media_cache:
            return media_cache[cache_key]

        media = self._resolved_media(obj, media_type)
        media_cache[cache_key] = media
        return media

    def _resolved_media(self, obj, media_type):
        # A map supplied by the view is authoritative: a missing key means the media is not stored locally.
        movie_map = self.context.get('movie_map')
        tv_map = self.context.get('tv_map')

        if media_type == MediaType.MOVIE and movie_map is not None:
            return movie_map.get(obj.tmdb_id)
        if media_type in (MediaType.TV, WatchEntryMediaType.EPISODE) and tv_map is not None:
            return tv_map.get(obj.tmdb_id)
        return self._local_media(obj, media_type)

    def _local_media(self, obj, media_type):
        from media.models import Movie, TVShow

        if media_type == MediaType.MOVIE:
            return Movie.objects.filter(tmdb_id=obj.tmdb_id).first()
        if media_type in (MediaType.TV, WatchEntryMediaType.EPISODE):
            return TVShow.objects.filter(tmdb_id=obj.tmdb_id).first()
        return None

    def _get_season(self, obj):
        media_type = getattr(obj, 'media_type', None)
        season_number = getattr(obj, 'season_number', None)
        if media_type != WatchEntryMediaType.EPISODE or season_number is None:
            return None

        cache = getattr(self, '_season_cache', None)
        if cache is None:
            cache = {}
            self._season_cache = cache

        cache_key = (obj.tmdb_id, season_number)
        if cache_key in cache:
            return cache[cache_key]

        from media.models import Season

        season_map = self.context.get('season_map')
        if season_map is not None:
            season = season_map.get(cache_key)
        else:
            season = Season.objects.filter(
                show__tmdb_id=obj.tmdb_id,
                season_number=season_number,
            ).first()
        cache[cache_key] = season
        return season

    def get_title(self, obj):
        media = self._get_media(obj)
        if media:
            media_type = getattr(obj, 'media_type', None)
            return getattr(media, 'title' if media_type == MediaType.MOVIE else 'name', '')
        return ''

    def get_poster_path(self, obj):
        media = self._get_media(obj)
        show_path = getattr(media, 'poster_path', '') if media else ''
        season = self._get_season(obj)
        if season is not None:
            return season.poster_path or show_path
        return show_path

    def get_poster_url(self, obj):
        path = self.get_poster_path(obj)
        if path:
            return f'https://image.tmdb.org/t/p/w500{path}'
        return None

    def get_vote_average(self, obj):
        media = self._get_media(obj)
        return getattr(media, 'vote_average', 0) if media else 0

    def get_release_date(self, obj):
        media = self._get_media(obj)
        if not media:
            return None
        media_type = getattr(obj, 'media_type', None)
        return media.release_date if media_type == MediaType.MOVIE else media.first_air_date


class WatchEntrySerializer(MediaCardSerializer):
    show_name = serializers.SerializerMethodField()
    episode_type = serializers.SerializerMethodField()

    class Meta:
        model = WatchEntry
        fields = [
            'id', 'media_type', 'tmdb_id', 'watched_at',
            'season_number', 'episode_number', 'created_at', 'title', 'poster_path',
            'poster_url', 'vote_average', 'show_name', 'episode_type'
        ]
        read_only_fields = ['id', 'created_at']

    def _get_episode(self, obj):
        if obj.media_type != WatchEntryMediaType.EPISODE or obj.season_number is None or obj.episode_number is None:
            return None
        season = self._get_season(obj)
        if season is None:
            return None

        episode_cache = self._episode_cache_field()
        cache_key = (season.id, obj.episode_number)
        if cache_key in episode_cache:
            return episode_cache[cache_key]

        episode = self._resolved_episode(obj, season)
        episode_cache[cache_key] = episode
        return episode

    def _episode_cache_field(self):
        cache = getattr(self, '_episode_cache', None)
        if cache is None:
            cache = {}
            self._episode_cache = cache
        return cache

    def _resolved_episode(self, obj, season):
        episode_map = self.context.get('episode_map')
        if episode_map is not None:
            return episode_map.get((obj.tmdb_id, obj.season_number, obj.episode_number))
        from media.models import Episode

        return Episode.objects.filter(season=season, episode_number=obj.episode_number).first()

    def get_title(self, obj):
        if obj.media_type == WatchEntryMediaType.EPISODE:
            episode = self._get_episode(obj)
            if episode and episode.name:
                return episode.name

            if obj.episode_number is not None:
                return f'Episode {obj.episode_number}'
            return f'Episode #{obj.tmdb_id}'
        return super().get_title(obj)

    def get_show_name(self, obj):
        if obj.media_type == WatchEntryMediaType.EPISODE:
            show = self._get_media(obj)
            return show.name if show else None
        return None

    def get_episode_type(self, obj):
        episode = self._get_episode(obj)
        return episode.episode_type if episode else ''


class RatingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Rating
        fields = ['id', 'media_type', 'tmdb_id', 'score', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']


class WatchlistSerializer(MediaCardSerializer):
    user_status = serializers.SerializerMethodField()
    added_at = serializers.SerializerMethodField()

    class Meta:
        model = UserMediaStatus
        fields = [
            'id', 'media_type', 'tmdb_id', 'title', 'poster_path', 'poster_url', 'vote_average',
            'release_date', 'user_status', 'added_at'
        ]
        read_only_fields = ['id', 'added_at']

    def get_user_status(self, obj):
        status_map = self.context.get('status_map') or {}
        return status_map.get((obj.media_type, obj.tmdb_id))

    def get_added_at(self, obj):
        return obj.status_changed_at or obj.created_at

class ReviewSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        model = Review
        fields = [
            'id', 'username', 'media_type', 'tmdb_id',
            'content', 'contains_spoilers', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'username', 'created_at', 'updated_at']


class CustomListSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    item_count = serializers.SerializerMethodField()
    collaborators = serializers.SerializerMethodField()
    collaborator_users = serializers.SerializerMethodField()
    contains_item = serializers.SerializerMethodField()
    contains_item_id = serializers.SerializerMethodField()
    collaborator_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=get_user_model().objects.filter(is_active=True),
        required=False,
        write_only=True,
    )

    class Meta:
        model = CustomList
        fields = [
            'id', 'username', 'name', 'description', 'privacy', 'item_count',
            'collaborators', 'collaborator_users', 'collaborator_ids',
            'contains_item', 'contains_item_id', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'username', 'contains_item', 'contains_item_id', 'created_at', 'updated_at']

    def get_item_count(self, obj):
        item_total = getattr(obj, 'item_total', None)
        return item_total if item_total is not None else obj.items.count()

    def get_collaborators(self, obj):
        return [row['id'] for row in self.get_collaborator_users(obj)]

    def get_collaborator_users(self, obj):
        # .all() reuses collaboratorships__user when the view prefetched it.
        return [
            {'id': collaboratorship.user.id, 'username': collaboratorship.user.username}
            for collaboratorship in obj.collaboratorships.all()
        ]

    def get_contains_item(self, obj):
        membership = self.context.get('membership_map')
        if membership is None:
            return False
        return obj.pk in membership

    def get_contains_item_id(self, obj):
        membership = self.context.get('membership_map')
        if membership is None:
            return None
        return membership.get(obj.pk)

    def _save_collaborators(self, custom_list, collaborators):
        owner_id = custom_list.user_id
        collaborator_ids = {user.id for user in collaborators}
        if owner_id in collaborator_ids:
            raise serializers.ValidationError({'collaborator_ids': _('The list owner cannot be a collaborator.')})

        ListCollaborator.objects.filter(custom_list=custom_list).exclude(user_id__in=collaborator_ids).delete()
        existing_ids = set(
            ListCollaborator.objects.filter(custom_list=custom_list).values_list('user_id', flat=True)
        )
        ListCollaborator.objects.bulk_create([
            ListCollaborator(custom_list=custom_list, user=user)
            for user in collaborators
            if user.id not in existing_ids
        ])

    def create(self, validated_data):
        collaborators = validated_data.pop('collaborator_ids', [])
        with transaction.atomic():
            custom_list = super().create(validated_data)
            self._save_collaborators(custom_list, collaborators)
        return custom_list

    def update(self, instance, validated_data):
        collaborators = validated_data.pop('collaborator_ids', None)
        with transaction.atomic():
            custom_list = super().update(instance, validated_data)
            if collaborators is not None:
                self._save_collaborators(custom_list, collaborators)
        return custom_list


class ListItemSerializer(MediaCardSerializer):
    user_status = serializers.SerializerMethodField()

    class Meta:
        model = ListItem
        fields = [
            'id', 'media_type', 'tmdb_id', 'title', 'poster_path', 'poster_url', 'vote_average',
            'release_date', 'user_status', 'added_at', 'custom_order'
        ]
        read_only_fields = ['id', 'added_at', 'custom_order']

    def get_user_status(self, obj):
        status_map = self.context.get('status_map') or {}
        return status_map.get((obj.media_type, obj.tmdb_id))

class DataTransferJobSerializer(serializers.ModelSerializer):
    output_url = serializers.SerializerMethodField()
    output_filename = serializers.SerializerMethodField()

    class Meta:
        model = DataTransferJob
        fields = [
            'id', 'job_type', 'data_format', 'source', 'import_mode', 'overwrite_existing', 'status', 'total_items',
            'processed_items', 'error_message', 'output_url', 'output_filename', 'metadata', 'created_at', 'updated_at'
        ]

    def get_output_filename(self, obj):
        return os.path.basename(obj.output_file.name) if obj.output_file else None

    def get_output_url(self, obj):
        if not obj.output_file:
            return None
        url = reverse('data_job_file', kwargs={'pk': obj.pk})
        request = self.context.get('request')
        return request.build_absolute_uri(url) if request else url


class ApiImportConfirmSerializer(serializers.Serializer):
    frequency = serializers.ChoiceField(choices=ApiImportFrequency.choices)
    run_at = serializers.TimeField(required=False)
    import_mode = serializers.ChoiceField(choices=DataImportMode.choices)

    def validate(self, attrs):
        if attrs['frequency'] != ApiImportFrequency.ONCE and 'run_at' not in attrs:
            raise serializers.ValidationError({'run_at': _('run_at is required for recurring imports.')})
        return attrs


class ApiImportSyncSerializer(serializers.Serializer):
    import_mode = serializers.ChoiceField(choices=DataImportMode.choices)


class ApiImportScheduleSerializer(serializers.Serializer):
    id = serializers.IntegerField(required=False)
    run_at = serializers.TimeField()
    import_mode = serializers.ChoiceField(choices=DataImportMode.choices)


class ApiImportSettingsSerializer(serializers.Serializer):
    schedules = ApiImportScheduleSerializer(many=True, allow_empty=False)

    def validate_schedules(self, schedules):
        if len({schedule['run_at'] for schedule in schedules}) != len(schedules):
            raise serializers.ValidationError(_('Each scheduled import needs a different time.'))
        return schedules


class RecurrentImportSerializer(serializers.ModelSerializer):
    run_at = serializers.TimeField(format='%H:%M')

    class Meta:
        model = RecurrentImport
        fields = ['id', 'run_at', 'import_mode', 'next_run_at']
        read_only_fields = fields


def _schedule_list(user_id, source: str):
    return RecurrentImportSerializer(schedules_for(user_id, source).order_by('run_at'), many=True).data


class _ConnectionSerializer(serializers.ModelSerializer):
    import_source: str

    schedules = serializers.SerializerMethodField()
    last_run = serializers.SerializerMethodField()

    def get_schedules(self, connection):
        return _schedule_list(connection.user_id, self.import_source)

    def get_last_run(self, connection):
        return last_run(connection.user_id, self.import_source)


class WetrakrConnectionSerializer(_ConnectionSerializer):
    import_source = DataTransferSource.WETRAKR

    class Meta:
        model = WetrakrConnection
        fields = ['pending', 'needs_reconnect', 'two_way_sync', 'schedules', 'last_run']
        read_only_fields = ['pending', 'needs_reconnect', 'two_way_sync']


class WetrakrFailedSendSerializer(serializers.ModelSerializer):
    title = serializers.CharField(read_only=True)
    stopped = serializers.ReadOnlyField()

    class Meta:
        model = WetrakrFailedSend
        fields = [
            'id', 'action', 'media_type', 'tmdb_id', 'title', 'args', 'attempts', 'stopped', 'last_error', 'created_at',
        ]


class AniListConnectionSerializer(_ConnectionSerializer):
    import_source = DataTransferSource.ANILIST

    class Meta:
        model = AniListConnection
        fields = ['pending', 'needs_reconnect', 'access_expires_at', 'anilist_username', 'schedules', 'last_run']
        read_only_fields = ['pending', 'needs_reconnect', 'access_expires_at', 'anilist_username']
