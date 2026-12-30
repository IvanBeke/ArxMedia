from rest_framework import serializers

from .models import AniListMedia, Episode, Genre, Movie, Season, TVShow


class AniListMediaSerializer(serializers.ModelSerializer):
    title = serializers.ReadOnlyField()
    subtitle = serializers.ReadOnlyField()
    year = serializers.ReadOnlyField()
    anilist_url = serializers.ReadOnlyField()
    mal_url = serializers.ReadOnlyField()

    class Meta:
        model = AniListMedia
        fields = [
            'anilist_id', 'mal_id', 'media_type', 'format', 'status', 'title', 'subtitle', 'description',
            'cover_url', 'banner_url', 'start_date', 'end_date', 'season', 'season_year', 'year', 'episodes',
            'duration', 'chapters', 'volumes', 'genres', 'mean_score', 'synced_at', 'anilist_url', 'mal_url',
        ]
        read_only_fields = fields


class GenreSerializer(serializers.ModelSerializer):
    class Meta:
        model = Genre
        fields = ['id', 'tmdb_id', 'name']


class MovieSerializer(serializers.ModelSerializer):
    genres = GenreSerializer(many=True, read_only=True)
    poster_url = serializers.ReadOnlyField()
    backdrop_url = serializers.ReadOnlyField()
    metadata_updated_at = serializers.DateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = Movie
        fields = [
            'id', 'tmdb_id', 'title', 'original_title', 'overview', 'poster_path', 'backdrop_path',
            'poster_url', 'backdrop_url', 'release_date', 'runtime',
            'vote_average', 'vote_count', 'genres', 'language', 'language_name', 'tagline', 'status',
            'has_postcredits_scene', 'external_ids', 'metadata_updated_at'
        ]


class TVShowSerializer(serializers.ModelSerializer):
    genres = GenreSerializer(many=True, read_only=True)
    poster_url = serializers.ReadOnlyField()
    backdrop_url = serializers.ReadOnlyField()
    metadata_updated_at = serializers.DateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = TVShow
        fields = [
            'id', 'tmdb_id', 'name', 'original_title', 'overview', 'poster_path', 'backdrop_path',
            'poster_url', 'backdrop_url', 'first_air_date', 'last_air_date',
            'number_of_seasons', 'number_of_episodes', 'vote_average', 'vote_count',
            'genres', 'language', 'language_name', 'status', 'episode_runtime',
            'external_ids', 'metadata_updated_at'
        ]


class EpisodeSerializer(serializers.ModelSerializer):
    still_url = serializers.ReadOnlyField()
    air_time = serializers.ReadOnlyField()
    air_date = serializers.ReadOnlyField(source='display_air_date')
    runtime = serializers.IntegerField(source='effective_runtime', read_only=True)
    cast = serializers.SerializerMethodField()
    guest_stars = serializers.SerializerMethodField()
    crew = serializers.SerializerMethodField()

    class Meta:
        model = Episode
        fields = [
            'id', 'tmdb_id', 'episode_number', 'name', 'overview',
            'still_path', 'still_url', 'air_date', 'air_time',
            'broadcast_start', 'runtime', 'vote_average', 'vote_count',
            'episode_type', 'external_ids', 'cast', 'guest_stars', 'crew'
        ]

    def get_cast(self, obj):
        credits = getattr(obj, 'credits', None)
        if credits:
            return credits.cast
        return []

    def get_guest_stars(self, obj):
        credits = getattr(obj, 'credits', None)
        if credits:
            return credits.guest_stars
        return []

    def get_crew(self, obj):
        credits = getattr(obj, 'credits', None)
        if credits:
            return credits.crew
        return []


class SeasonBriefSerializer(serializers.ModelSerializer):
    poster_url = serializers.ReadOnlyField()
    air_date = serializers.SerializerMethodField()
    episode_count = serializers.SerializerMethodField()

    class Meta:
        model = Season
        fields = ['id', 'season_number', 'name', 'overview', 'poster_path', 'poster_url', 'air_date', 'episode_count', 'vote_average', 'vote_count']

    def get_air_date(self, obj):
        # Prefer the annotated min air date from the list view to avoid one
        # query per season; fall back to the model property otherwise.
        if hasattr(obj, 'computed_air_date'):
            return obj.computed_air_date
        return obj.air_date

    def get_episode_count(self, obj):
        if hasattr(obj, 'actual_episode_count'):
            return obj.actual_episode_count
        return obj.episodes.count()


class SeasonSerializer(serializers.ModelSerializer):
    episodes = serializers.SerializerMethodField()
    poster_url = serializers.ReadOnlyField()
    episode_count = serializers.SerializerMethodField()

    class Meta:
        model = Season
        fields = [
            'id', 'tmdb_id', 'season_number', 'name', 'overview',
            'poster_path', 'poster_url', 'air_date', 'episode_count',
            'vote_average', 'vote_count', 'external_ids', 'episodes'
        ]

    def get_episode_count(self, obj):
        if hasattr(obj, 'actual_episode_count'):
            return obj.actual_episode_count
        return obj.episodes.count()

    def get_episodes(self, obj):
        # Episode.Meta orders by episode_number; .all() keeps the view's credits prefetch.
        return EpisodeSerializer(obj.episodes.all(), many=True).data


class EpisodeHeatmapSerializer(serializers.Serializer):
    episode = serializers.IntegerField(source='display_number')
    rating = serializers.FloatField(source='vote_average')


class SeasonHeatmapSerializer(serializers.Serializer):
    season = serializers.IntegerField(source='season_number')
    episodes = EpisodeHeatmapSerializer(many=True)
