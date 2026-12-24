<template>
  <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
    <div class="flex flex-wrap items-end justify-between gap-3 mb-6">
      <div>
        <h1 class="font-display text-2xl text-primary font-semibold">{{ title }}</h1>
        <p class="text-muted text-sm">{{ t(mediaType === 'anime' ? 'my_anime_subtitle' : 'my_manga_subtitle') }}</p>
      </div>
      <p v-if="!loading" class="text-sm text-muted">{{ t('anime_manga_entry_count', { count }) }}</p>
    </div>

    <AnimeMangaFilterBar ref="filterBarRef" :media-type="mediaType" :page="currentPage" @change="onFilterBarChange" />

    <div v-if="loading" class="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <div v-for="n in 8" :key="n" class="h-40 rounded-lg skeleton"></div>
    </div>

    <template v-else-if="rows.length">
      <div class="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <AnimeMangaRow v-for="entry in rows" :key="entry.media.anilist_id" :entry="entry" editable @changed="load" @error="onRowError" />
      </div>
      <PaginationControls
        v-model:page="currentPage"
        :count="count"
        :loaded-count="lastLoadedCount"
        :disabled="loading"
        @go="currentPage = $event"
      />
      <p v-if="errorMsg" role="alert" class="mt-3 text-sm text-red-400">{{ errorMsg }}</p>
    </template>

    <LoadError v-else-if="errorMsg" :message="errorMsg" @retry="load" />

    <div v-else class="card p-10 text-center">
      <p class="text-sm text-muted mb-3">{{ t('anime_manga_empty') }}</p>
      <button type="button" class="btn-primary text-sm" @click="resetFilters">{{ t('list_clear_filters') }}</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { trackingAPI } from '@/api'
import AnimeMangaFilterBar, { type AnimeMangaFilters } from '@/components/AnimeMangaFilterBar.vue'
import AnimeMangaRow from '@/components/AnimeMangaRow.vue'
import LoadError from '@/components/LoadError.vue'
import PaginationControls from '@/components/PaginationControls.vue'
import { usePageTitle } from '@/composables/usePageTitle'
import { usePagedFilteredList } from '@/composables/usePagedFilteredList'
import { useI18n } from '@/i18n'
import type { AniListMediaType, AnimeMangaEntry } from '@/types/api'

const props = defineProps<{ mediaType: AniListMediaType }>()
const { t } = useI18n()
const title = computed(() => t(props.mediaType === 'anime' ? 'page_my_anime' : 'page_my_manga'))
usePageTitle(title)

const {
  loading, rows, errorMsg, count, currentPage, lastLoadedCount, filterBarRef, onFilterBarChange, load, onRowError, resetFilters,
} = usePagedFilteredList<AnimeMangaEntry, AnimeMangaFilters>({
  fetcher: (params, request) => trackingAPI.getAnimeManga(params, request),
  initialFilters: { search: '', statuses: [], sort: 'updated', direction: 'desc' },
  toParams: ({ search, statuses, sort, direction }, page) => ({
    media_type: props.mediaType,
    page,
    sort,
    direction,
    ...(search ? { search } : {}),
    ...(statuses.length ? { status: statuses } : {}),
  }),
  loadErrorMessage: t('anime_manga_load_failed'),
})
</script>
