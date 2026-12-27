<template>
  <article class="card p-3 md:p-4">
    <div class="flex gap-3 md:gap-4">
      <RouterLink :to="link" class="w-[90px] h-[135px] rounded-md overflow-hidden bg-surface-200 flex-shrink-0 border border-surface-200">
        <img v-if="media.cover_url" :src="media.cover_url" :alt="media.title" class="w-full h-full object-cover" loading="lazy">
      </RouterLink>

      <div class="flex-1 min-w-0">
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0 flex-1">
            <RouterLink :to="link" class="block truncate text-lg sm:text-xl leading-tight font-display text-primary font-semibold hover:text-brand-400" :title="media.title">{{ media.title }}</RouterLink>
            <p v-if="media.subtitle" class="truncate text-xs text-muted" :title="media.subtitle">{{ media.subtitle }}</p>
          </div>
          <AnimeMangaStatusMenu
            v-if="editable"
            compact
            :anilist-id="media.anilist_id"
            :media-type="media.media_type"
            :status="entry.status"
            @changed="emit('changed')"
            @error="emit('error', $event)"
          />
        </div>

        <div class="mt-1 flex items-center gap-1.5 flex-wrap">
          <span class="status-pill" :class="statusClass" data-testid="status">{{ animeMangaStatusLabel(entry.status, media.media_type, t) }}</span>
          <UserRating v-if="entry.score" :value="entry.score" size="xs" />
        </div>

        <p class="mt-2 text-sm text-secondary">
          <span>{{ entry.progress }}/{{ total || '?' }}</span>
          <span v-if="media.media_type === 'manga'"> · {{ t('anime_manga_volumes_short') }} {{ entry.progress_volumes }}/{{ media.volumes || '?' }}</span>
          <span v-if="dates" data-testid="dates"> · {{ dates }}</span>
        </p>

        <p class="mt-1 text-xs text-muted">
          {{ anilistFormatLabel(media.format, media.media_type, t) }}<template v-if="media.year"> · {{ media.year }}</template>
        </p>
      </div>
    </div>
  </article>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import AnimeMangaStatusMenu from '@/components/AnimeMangaStatusMenu.vue'
import UserRating from '@/components/UserRating.vue'
import { useI18n } from '@/i18n'
import { ANIME_MANGA_STATUS_CLASSES, anilistFormatLabel, anilistLink, animeMangaStatusLabel } from '@/utils/animeManga'
import { formatIsoAsDDMMYYYY } from '@/utils/temporal'
import type { AnimeMangaEntry } from '@/types/api'

const props = withDefaults(defineProps<{ entry: AnimeMangaEntry; editable?: boolean }>(), { editable: false })
const emit = defineEmits<{ changed: []; error: [message: string] }>()

const { t } = useI18n()
const media = computed(() => props.entry.media)
const link = computed(() => anilistLink(media.value))
const total = computed(() => (media.value.media_type === 'anime' ? media.value.episodes : media.value.chapters))
const statusClass = computed(() => ANIME_MANGA_STATUS_CLASSES[props.entry.status])
const dates = computed(() => {
  const { started_on: started, completed_on: completed } = props.entry
  return [
    started ? t('anime_manga_started_on', { date: formatIsoAsDDMMYYYY(started) }) : '',
    completed ? t('anime_manga_completed_on', { date: formatIsoAsDDMMYYYY(completed) }) : '',
  ].filter(Boolean).join(' · ')
})
</script>

<style scoped src="../assets/rowControls.css"></style>
