<template>
  <div class="card filter-controls mb-5 p-3 md:p-4 space-y-3">
    <div class="flex flex-col lg:flex-row gap-2">
      <div ref="advancedRef" class="relative">
        <FilterAdvancedTrigger
          :label="t('filter_bar_advanced')"
          :count="filters.statuses.length"
          data-testid="advanced"
          :aria-expanded="advancedOpen"
          @click="toggleAdvanced"
        />

        <div v-if="advancedOpen" class="control-panel left-0 w-[20rem] max-w-[85vw] p-3 space-y-3">
          <div class="space-y-2">
            <p class="text-xs text-muted">{{ t('filter_bar_user_status') }}</p>
            <AnimeMangaStatusChips v-model="staged" :media-type="mediaType" />
          </div>
          <div class="flex items-center justify-between pt-1 border-t border-surface-200">
            <button type="button" class="btn-ghost text-xs px-3 py-1.5" @click="applyStatuses([])">{{ t('filter_bar_clear_all') }}</button>
            <button type="button" class="btn-primary text-xs px-3 py-1.5" data-testid="apply" @click="applyStatuses(staged)">{{ t('filter_bar_apply') }}</button>
          </div>
        </div>
      </div>

      <div class="relative flex-1">
        <input
          v-model="draftSearch"
          type="text"
          class="input text-sm pl-10"
          :placeholder="t('anime_manga_search_placeholder')"
          :aria-label="t('anime_manga_search_placeholder')"
          @keydown.enter="apply({ search: draftSearch.trim() })"
        >
        <Search class="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted" aria-hidden="true" />
      </div>

      <FilterSortMenu :options="sortMenuOptions" :model-value="filters.sort" @select="setSort" />

      <FilterDirectionButton :direction="filters.direction" @change="apply({ direction: $event })" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter, type LocationQueryRaw } from 'vue-router'
import { onClickOutside } from '@vueuse/core'
import { Search } from '@lucide/vue'
import AnimeMangaStatusChips from '@/components/AnimeMangaStatusChips.vue'
import FilterAdvancedTrigger from '@/components/FilterAdvancedTrigger.vue'
import FilterDirectionButton from '@/components/FilterDirectionButton.vue'
import FilterSortMenu from '@/components/FilterSortMenu.vue'
import { useI18n, type MessageKey } from '@/i18n'
import { ANIME_MANGA_STATUSES } from '@/utils/animeManga'
import { parsePage } from '@/utils/pagination'
import type { AniListMediaType, AnimeMangaStatus } from '@/types/api'

export interface AnimeMangaFilters { search: string; statuses: AnimeMangaStatus[]; sort: string; direction: 'asc' | 'desc' }

const props = defineProps<{ mediaType: AniListMediaType; page: number }>()
const emit = defineEmits<{ change: [payload: { source: 'hydrate'; filters: AnimeMangaFilters }] }>()

const { t } = useI18n()
const route = useRoute()
const router = useRouter()

const sortOptions: { value: string; label: MessageKey }[] = [
  { value: 'updated', label: 'anime_manga_sort_updated' },
  { value: 'added', label: 'filter_bar_sort_added_at' },
  { value: 'title', label: 'filter_bar_sort_title' },
  { value: 'progress', label: 'anime_manga_progress' },
  { value: 'score', label: 'anime_manga_score' },
  { value: 'started', label: 'filter_bar_sort_started_date' },
  { value: 'completed', label: 'anime_manga_sort_completed' },
  { value: 'release_date', label: 'watch_option_release' },
]
const defaultDirection = (sort: string) => (sort === 'title' ? 'asc' : 'desc')

// The URL is the only source of the applied filters.
const filters = computed<AnimeMangaFilters>(() => {
  const { query } = route
  const sort = sortOptions.find((option) => option.value === query.sort)?.value ?? 'updated'
  const requested = [query.status].flat()
  return {
    search: typeof query.search === 'string' ? query.search : '',
    statuses: ANIME_MANGA_STATUSES.filter((status) => requested.includes(status)),
    sort,
    direction: query.direction === 'asc' || query.direction === 'desc' ? query.direction : defaultDirection(sort),
  }
})

const draftSearch = ref('')
const staged = ref<AnimeMangaStatus[]>([])
const advancedOpen = ref(false)
const advancedRef = ref<HTMLElement | null>(null)

const sortMenuOptions = computed(() => sortOptions.map(({ value, label }) => ({ value, label: t(label) })))

onClickOutside(advancedRef, () => { advancedOpen.value = false })

watch(() => JSON.stringify(filters.value), () => {
  draftSearch.value = filters.value.search
  emit('change', { source: 'hydrate', filters: filters.value })
}, { immediate: true })

function pushQuery(next: AnimeMangaFilters, page: number) {
  const query: LocationQueryRaw = { ...route.query }
  for (const key of ['search', 'status', 'sort', 'direction', 'page']) delete query[key]
  if (next.search) query.search = next.search
  if (next.statuses.length) query.status = next.statuses
  if (next.sort !== 'updated') query.sort = next.sort
  if (next.direction !== defaultDirection(next.sort)) query.direction = next.direction
  if (page > 1) query.page = String(page)
  void router.push({ query })
}

function apply(changes: Partial<AnimeMangaFilters>) {
  pushQuery({ ...filters.value, ...changes }, 1)
}

function toggleAdvanced() {
  staged.value = [...filters.value.statuses]
  advancedOpen.value = !advancedOpen.value
}

function applyStatuses(statuses: AnimeMangaStatus[]) {
  advancedOpen.value = false
  apply({ statuses })
}

function setSort(sort: string) {
  apply({ sort, direction: defaultDirection(sort) })
}

watch(() => props.page, (page) => {
  if (page !== parsePage(route.query.page)) pushQuery(filters.value, page)
})

defineExpose({ clearAll: () => apply({ search: '', statuses: [], sort: 'updated', direction: 'desc' }) })
</script>

<style scoped src="../assets/menuControls.css"></style>
<style scoped src="../assets/filterControls.css"></style>
