from django.db import models
from django.db.models import Q
from django.db.models.functions import Coalesce
from django.utils import timezone


class Genre(models.Model):
    tmdb_id = models.IntegerField(unique=True)
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Movie(models.Model):
    tmdb_id = models.IntegerField(unique=True)
    title = models.CharField(max_length=500)
    overview = models.TextField(blank=True)
    poster_path = models.CharField(max_length=200, blank=True)
    backdrop_path = models.CharField(max_length=200, blank=True)
    release_date = models.DateField(null=True, blank=True)
    runtime = models.IntegerField(null=True, blank=True)
    vote_average = models.FloatField(default=0)
    vote_count = models.IntegerField(default=0)
    genres = models.ManyToManyField(Genre, blank=True)
    language = models.CharField(max_length=10, blank=True)
    language_name = models.CharField(max_length=100, blank=True)
    original_title = models.CharField(max_length=500, blank=True)
    tagline = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=50, blank=True)
    has_postcredits_scene = models.BooleanField(default=False)
    external_ids = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['release_date']),
        ]

    def __str__(self):
        return self.title

    @property
    def poster_url(self):
        if self.poster_path:
            return f'https://image.tmdb.org/t/p/w500{self.poster_path}'
        return None

    @property
    def backdrop_url(self):
        if self.backdrop_path:
            return f'https://image.tmdb.org/t/p/w1280{self.backdrop_path}'
        return None


class TVShow(models.Model):
    FINAL_STATUSES = frozenset({'ended', 'canceled', 'cancelled'})
    tmdb_id = models.IntegerField(unique=True)
    name = models.CharField(max_length=500)
    overview = models.TextField(blank=True)
    poster_path = models.CharField(max_length=200, blank=True)
    backdrop_path = models.CharField(max_length=200, blank=True)
    first_air_date = models.DateField(null=True, blank=True)
    last_air_date = models.DateField(null=True, blank=True)
    number_of_seasons = models.IntegerField(default=0)
    number_of_episodes = models.IntegerField(default=0)
    vote_average = models.FloatField(default=0)
    vote_count = models.IntegerField(default=0)
    genres = models.ManyToManyField(Genre, blank=True)
    language = models.CharField(max_length=10, blank=True)
    language_name = models.CharField(max_length=100, blank=True)
    original_title = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=50, blank=True)
    external_ids = models.JSONField(default=dict, blank=True)
    episode_runtime = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return self.name

    @property
    def poster_url(self):
        if self.poster_path:
            return f'https://image.tmdb.org/t/p/w500{self.poster_path}'
        return None

    @property
    def backdrop_url(self):
        if self.backdrop_path:
            return f'https://image.tmdb.org/t/p/w1280{self.backdrop_path}'
        return None

    @property
    def is_final(self):
        return (self.status or '').strip().lower() in self.FINAL_STATUSES


class Season(models.Model):
    show = models.ForeignKey(TVShow, on_delete=models.CASCADE, related_name='seasons')
    tmdb_id = models.IntegerField()
    season_number = models.IntegerField()
    name = models.CharField(max_length=200)
    overview = models.TextField(blank=True)
    poster_path = models.CharField(max_length=200, blank=True)
    vote_average = models.FloatField(default=0)
    vote_count = models.IntegerField(default=0)
    external_ids = models.JSONField(default=dict, blank=True)

    class Meta:
        unique_together = ('show', 'season_number')

    def __str__(self):
        return f'{self.show.name} - Season {self.season_number}'

    @property
    def episode_count(self):
        return self.episodes.count()

    @property
    def air_date(self):
        return self.episodes.order_by('episode_number').values_list('air_date', flat=True).first()

    @property
    def poster_url(self):
        if self.poster_path:
            return f'https://image.tmdb.org/t/p/w500{self.poster_path}'
        return None


class EpisodeQuerySet(models.QuerySet):
    def regular(self):
        return self.filter(Episode.regular_q())

    def specials(self):
        return self.filter(Episode.specials_q())

    def released(self, now=None, *, include_specials=False):
        return self.filter(Episode.released_q(now, include_specials=include_specials))

    def upcoming(self, now=None, *, include_specials=False, include_today=False):
        return self.filter(Episode.upcoming_q(
            now, include_specials=include_specials, include_today=include_today
        ))


class Episode(models.Model):
    season = models.ForeignKey(Season, on_delete=models.CASCADE, related_name='episodes')
    tmdb_id = models.IntegerField()
    episode_number = models.IntegerField()
    name = models.CharField(max_length=300)
    overview = models.TextField(blank=True)
    still_path = models.CharField(max_length=200, blank=True)
    air_date = models.DateField(null=True, blank=True)
    broadcast_start = models.DateTimeField(null=True, blank=True)
    runtime = models.IntegerField(null=True, blank=True)
    vote_average = models.FloatField(default=0)
    vote_count = models.IntegerField(default=0)
    episode_type = models.CharField(max_length=50, blank=True)
    external_ids = models.JSONField(default=dict, blank=True)
    next_episode = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL, related_name='previous_episodes'
    )
    objects = EpisodeQuerySet.as_manager()

    class Meta:
        unique_together = ('season', 'episode_number')
        ordering = ['episode_number']
        indexes = [
            models.Index(fields=['air_date']),
        ]

    def __str__(self):
        return f'{self.season.show.name} S{self.season.season_number:02d}E{self.episode_number:02d} - {self.name}'

    @property
    def still_url(self):
        if self.still_path:
            return f'https://image.tmdb.org/t/p/w300{self.still_path}'
        return None

    @staticmethod
    def effective_runtime_expression():
        """ORM expression mirroring effective_runtime for annotations and aggregates."""
        return Coalesce('runtime', 'season__show__episode_runtime')

    @property
    def effective_runtime(self):
        """Episode runtime with the show's default episode runtime as fallback."""
        return self.runtime or self.season.show.episode_runtime

    @property
    def local_broadcast_datetime(self):
        return timezone.localtime(self.broadcast_start) if self.broadcast_start else None

    @property
    def air_time(self):
        local_datetime = self.local_broadcast_datetime
        return local_datetime.strftime('%H:%M') if local_datetime else ''

    @property
    def display_air_date(self):
        local_datetime = self.local_broadcast_datetime
        return local_datetime or self.air_date

    @property
    def is_released(self):
        if self.broadcast_start:
            return self.broadcast_start <= timezone.now()
        return bool(self.air_date and self.air_date <= timezone.localdate())

    @classmethod
    def released_q(cls, now=None, *, include_specials=False):
        now = now or timezone.now()
        released = (
            Q(broadcast_start__lte=now)
            | Q(broadcast_start__isnull=True, air_date__lte=timezone.localtime(now).date())
        )
        return released if include_specials else cls.regular_q() & released

    @classmethod
    def regular_q(cls):
        return Q(season__season_number__gt=0)

    @classmethod
    def specials_q(cls):
        return Q(season__season_number=0)

    @classmethod
    def upcoming_q(cls, now=None, *, include_specials=False, include_today=False):
        now = now or timezone.now()
        season_filter = Q() if include_specials else cls.regular_q()
        air_date_lookup = 'air_date__gte' if include_today else 'air_date__gt'
        return season_filter & (
            Q(broadcast_start__gt=now)
            | Q(broadcast_start__isnull=True, **{air_date_lookup: timezone.localtime(now).date()})
        )


class AniListMediaType(models.TextChoices):
    ANIME = 'anime', 'Anime'
    MANGA = 'manga', 'Manga'


class AniListMedia(models.Model):
    """An anime or manga from AniList; AniList ids are unique across both types."""

    anilist_id = models.IntegerField(unique=True)
    mal_id = models.IntegerField(null=True, blank=True, db_index=True)
    media_type = models.CharField(max_length=5, choices=AniListMediaType.choices)
    format = models.CharField(max_length=10, blank=True)
    status = models.CharField(max_length=20, blank=True)
    title_romaji = models.CharField(max_length=500, blank=True)
    title_english = models.CharField(max_length=500, blank=True)
    description = models.TextField(blank=True)
    cover_url = models.URLField(max_length=500, blank=True)
    banner_url = models.URLField(max_length=500, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    season = models.CharField(max_length=10, blank=True)
    season_year = models.IntegerField(null=True, blank=True)
    episodes = models.IntegerField(null=True, blank=True)
    duration = models.IntegerField(null=True, blank=True)
    chapters = models.IntegerField(null=True, blank=True)
    volumes = models.IntegerField(null=True, blank=True)
    genres = models.JSONField(default=list, blank=True)
    mean_score = models.IntegerField(null=True, blank=True)
    is_adult = models.BooleanField(default=False)
    synced_at = models.DateTimeField()

    def __str__(self):
        return self.title

    @property
    def title(self):
        return self.title_romaji or self.title_english

    @property
    def subtitle(self):
        return self.title_english if self.title_english and self.title_english != self.title else ''

    @property
    def year(self):
        return self.season_year or (self.start_date.year if self.start_date else None)

    @property
    def anilist_url(self):
        return f'https://anilist.co/{self.media_type}/{self.anilist_id}'

    @property
    def mal_url(self):
        return f'https://myanimelist.net/{self.media_type}/{self.mal_id}' if self.mal_id else None


class EpisodeCredit(models.Model):
    episode = models.OneToOneField(Episode, on_delete=models.CASCADE, related_name='credits')
    cast = models.JSONField(default=list, blank=True)
    crew = models.JSONField(default=list, blank=True)
    guest_stars = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Credits for {self.episode}'
