<template>
  <div class="grid grid-cols-2 md:grid-cols-4 gap-3">
    <StatCard v-for="card in cards" :key="card.key" :value="card.value" :title="card.title" />
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import StatCard from '@/components/StatCard.vue'
import { useI18n } from '@/i18n'
import { formatHoursMinutes } from '@/utils/progress'
import type { AnimeMangaStats, LibraryStats, RatingStats, WatchCountStats, WatchTimeStats } from '@/types/api'

const props = defineProps<{
  watchCount: WatchCountStats
  watchTime: WatchTimeStats
  ratings: RatingStats
  animeManga: AnimeMangaStats
  /** Without it the show and watchlist cards are left out. */
  library?: LibraryStats
}>()

const { t } = useI18n()

const cards = computed(() => {
  const { watchCount, ratings, library } = props
  const { anime, manga } = props.animeManga
  const movies = { key: 'movies', title: t('stats_movies_watched'), value: watchCount.movies_watched }
  const episodes = { key: 'episodes', title: t('stats_episodes_watched'), value: watchCount.episodes_watched }
  const watchTime = { key: 'watch_time', title: t('stats_watch_time'), value: formatHoursMinutes(props.watchTime.watch_time_minutes, false, t) }
  const avgRating = { key: 'avg_rating', title: t('stats_avg_rating'), value: ratings.average_rating ?? '–' }
  const animeAndManga = [
    // A title being repeated was completed before.
    { key: 'anime_completed', title: t('stats_anime_completed'), value: anime.statuses.completed + anime.statuses.repeating },
    { key: 'manga_completed', title: t('stats_manga_completed'), value: manga.statuses.completed + manga.statuses.repeating },
    { key: 'chapters', title: t('stats_chapters_read'), value: manga.chapters },
    { key: 'volumes', title: t('stats_volumes_read'), value: manga.volumes },
  ]
  if (!library) return [movies, episodes, watchTime, avgRating, ...animeAndManga]
  return [
    movies,
    { key: 'shows', title: t('stats_shows_watched'), value: library.show_statuses.watched },
    episodes,
    { key: 'watching', title: t('stats_shows_watching'), value: library.show_statuses.watching },
    watchTime,
    { key: 'ratings', title: t('stats_ratings'), value: ratings.ratings_count },
    { key: 'watchlist', title: t('page_watchlist'), value: library.watchlist_count },
    avgRating,
    ...animeAndManga,
  ]
})
</script>
