<template>
  <div class="grid grid-cols-1 lg:grid-cols-2 gap-6 lg:gap-10">
    <div v-for="block in blocks" :key="block.type" :data-testid="`stats-${block.type}`" class="min-w-0">
      <p class="text-xs text-muted mb-3">{{ block.title }}</p>
      <p v-if="!block.stats.total" class="text-sm text-muted">{{ t('stats_library_empty') }}</p>
      <template v-else>
        <dl class="grid grid-cols-2 sm:grid-cols-3 gap-3 text-sm mb-4">
          <div v-for="item in block.values" :key="item.label">
            <dt class="text-muted">{{ item.label }}</dt>
            <dd class="text-primary font-semibold">{{ item.value }}</dd>
          </div>
        </dl>
        <StatColumns v-if="block.stats.average_score !== null" compact :items="block.scores" />
        <p v-else class="text-sm text-muted">{{ t('stats_rating_distribution_empty') }}</p>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import StatColumns from '@/components/StatColumns.vue'
import { useI18n } from '@/i18n'
import { ANIME_MANGA_STATUSES, animeMangaStatusLabel } from '@/utils/animeManga'
import { formatHoursMinutes } from '@/utils/progress'
import { ratingColumns } from '@/utils/statsCharts'
import type { AniListMediaType, AnimeMangaStats, AnimeMangaTypeStats } from '@/types/api'

const props = defineProps<{ stats: AnimeMangaStats }>()
const { t } = useI18n()

const blocks = computed(() => {
  const { anime, manga } = props.stats
  const block = (type: AniListMediaType, stats: AnimeMangaTypeStats, totals: { label: string; value: string | number }[]) => ({
    type,
    stats,
    title: t(`anilist_type_${type}`),
    values: [
      ...ANIME_MANGA_STATUSES.map((status) => ({ label: animeMangaStatusLabel(status, type, t), value: stats.statuses[status] })),
      ...totals,
      { label: t('stats_avg_rating'), value: stats.average_score ?? '–' },
    ],
    scores: ratingColumns(stats.score_distribution.map((item) => item.count)),
  })
  return [
    block('anime', anime, [
      { label: t('history_filter_episodes'), value: anime.episodes },
      { label: t('stats_watch_time'), value: formatHoursMinutes(anime.minutes, false, t) },
    ]),
    block('manga', manga, [
      { label: t('anime_manga_chapters'), value: manga.chapters },
      { label: t('anime_manga_volumes'), value: manga.volumes },
    ]),
  ]
})
</script>
