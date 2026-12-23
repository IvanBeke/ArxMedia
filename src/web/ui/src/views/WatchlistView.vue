<template>
  <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
    <Transition name="fade">
      <div v-if="quickActionError" class="mb-4 px-3 py-2 bg-red-500/10 border border-red-500/20 text-red-400 rounded-md text-sm">
        {{ quickActionError }}
      </div>
    </Transition>

    <div class="flex flex-wrap items-end justify-between gap-3 mb-6">
      <div>
        <h1 class="font-display text-2xl text-primary font-semibold">{{ t('page_watchlist') }}</h1>
      </div>
      <CountRuntimeBadge :shows="counts.shows" :movies="counts.movies" :total-minutes="totalRuntimeMinutes" />
    </div>

    <MediaFilterBar
      kind="watchlist"
      media-type="all"
      :provider-status-options="availableProviderStatuses"
      :search-placeholder="t('filter_bar_search_placeholder')"
      ref="filterBarRef"
      :page="currentPage"
      :sync-url="true"
      @change="onFilterBarChange"
    />

    <div v-if="loading" class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
      <div v-for="n in 10" :key="n" class="aspect-[2/3] rounded-md skeleton"></div>
    </div>

    <div v-else-if="items.length">
      <!-- Keyed by the loaded page so that changing pages swaps the list without animating. -->
      <AnimatedList
        :key="loadedPage"
        class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4"
      >
        <div v-for="item in items" :key="`${item.media_type}-${item.id}`">
          <MediaCard
            :item="item"
            :media-type="item.media_type"
            confirm-watchlist-removal
            @error="showQuickActionError"
            @watchlist-removed="handleWatchlistRemoved"
          />
        </div>
      </AnimatedList>
      <PaginationControls
        v-model:page="currentPage"
        :count="count"
        :loaded-count="lastLoadedCount"
        :max-visible-pages="10"
        :disabled="loadingMore"
        @go="currentPage = $event"
      />
    </div>

    <div v-if="!loading && !items.length" class="card p-10 text-center">
      <p class="text-gray-500 text-sm mb-3">{{ t('watchlist_view_empty') }}</p>
      <RouterLink to="/search" class="btn-primary text-sm">{{ t('watchlist_view_find') }}</RouterLink>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { trackingAPI } from '@/api'
import AnimatedList from '@/components/AnimatedList.vue'
import MediaCard from '@/components/MediaCard.vue'
import MediaFilterBar from '@/components/MediaFilterBar.vue'
import PaginationControls from '@/components/PaginationControls.vue'
import CountRuntimeBadge from '@/components/CountRuntimeBadge.vue'
import { useI18n } from '@/i18n'
import { useFlashMessages } from '@/composables/useFlashMessages'
import { isAbortError, useLatestRequest } from '@/composables/useLatestRequest'
import { invalidPageRecovery, normalizePagedResponse } from '@/utils/pagination'
import { useQueryPageSync } from '@/composables/useQueryPageSync'
import type { MediaCard as MediaCardItem, MediaType, QueryParams } from '@/types/api'
import { usePageTitle } from '@/composables/usePageTitle'

interface MediaFilterState {
  search: string; sort: string; direction: string; mediaType: string; statuses: string[]
  providerStatuses: string[]; genres: string[]; hasUpcoming: boolean; newOnly: boolean
  missingRating: boolean; inWatchlist: boolean
}
interface MediaFilterChange { filters: MediaFilterState; source: 'hydrate' | 'interaction' }
interface WatchlistResponseExtras { total_runtime_minutes?: number; counts?: { shows?: number; movies?: number }; available_provider_statuses?: string[] }

const items = ref<MediaCardItem[]>([])
const loading = ref(true)
const loadingMore = ref(false)
const appliedFilters = ref<MediaFilterState>({
  search: '',
  sort: 'added_at',
  direction: 'asc',
  mediaType: 'all',
  statuses: [],
  providerStatuses: [],
  genres: [],
  hasUpcoming: false,
  newOnly: false,
  missingRating: false,
  inWatchlist: false,
})
const count = ref(0)
const loadedPage = ref(1)
const lastLoadedCount = ref(0)
const totalRuntimeMinutes = ref(0)
const counts = ref({ shows: 0, movies: 0 })
const availableProviderStatuses = ref<string[]>([])
const { errorMsg: quickActionError, showError: showQuickActionError } = useFlashMessages()
const { t } = useI18n()
usePageTitle(() => t('page_watchlist'))
const route = useRoute()
const filterBarRef = ref<{ clearAll: () => void } | null>(null)
const currentPage = useQueryPageSync(route)
const hydrated = ref(false)

function handleWatchlistRemoved(payload: { tmdb_id?: number; media_type: MediaType }) {
  const itemId = payload.tmdb_id
  if (!itemId) {
    return
  }
  items.value = items.value.filter((entry) => {
    const entryId = entry.tmdb_id || entry.id
    return entryId !== itemId
  })
}

const latestRequest = useLatestRequest()

async function load() {
  const signal = latestRequest.next()
  const page = currentPage.value
  const showFullLoader = page === 1 || items.value.length === 0
  if (showFullLoader) {
    loading.value = true
  } else {
    loadingMore.value = true
  }
  const filterState = appliedFilters.value
  const params: QueryParams = {
    ...(filterState.mediaType !== 'all' ? { media_type: filterState.mediaType } : {}),
    ...(filterState.search ? { search: filterState.search } : {}),
    ...(filterState.genres.length ? { genres: filterState.genres } : {}),
    ...(filterState.providerStatuses.length ? { provider_status: filterState.providerStatuses } : {}),
    sort: filterState.sort,
    direction: filterState.direction,
    page,
  }
  try {
    const data = await trackingAPI.getWatchlist(params, { signal })
    const paged = normalizePagedResponse<MediaCardItem>(data)
    if (paged.items.length || paged.count) {
      count.value = paged.count
      lastLoadedCount.value = paged.loadedCount
      items.value = paged.items
      loadedPage.value = page
    }
    const extras = data as typeof data & WatchlistResponseExtras
    totalRuntimeMinutes.value = Number.isFinite(extras.total_runtime_minutes) ? extras.total_runtime_minutes ?? 0 : 0
    availableProviderStatuses.value = extras.available_provider_statuses ?? []
    counts.value = {
      shows: Number.isFinite(extras.counts?.shows) ? extras.counts?.shows ?? 0 : 0,
      movies: Number.isFinite(extras.counts?.movies) ? extras.counts?.movies ?? 0 : 0,
    }
  } catch (error) {
    if (isAbortError(error)) return
    const recoveryPage = invalidPageRecovery(error, page)
    if (recoveryPage !== null) {
      currentPage.value = recoveryPage
      return
    }
    totalRuntimeMinutes.value = 0
    counts.value = { shows: 0, movies: 0 }
    throw error
  } finally {
    if (!signal.aborted) {
      if (showFullLoader) {
        loading.value = false
      } else {
        loadingMore.value = false
      }
    }
  }
}

function resetPage() {
  currentPage.value = 1
  count.value = 0
}

function onFilterBarChange(payload: MediaFilterChange) {
  const next = payload.filters
  const didChange = JSON.stringify(appliedFilters.value) !== JSON.stringify(next)
  appliedFilters.value = next
  hydrated.value = true
  if (didChange && payload.source === 'interaction') {
    resetPage()
  }
}

onMounted(() => {
  if (!hydrated.value) hydrated.value = true
})

watch(
  [appliedFilters, currentPage, hydrated],
  async () => {
    if (!hydrated.value) return
    await load()
  },
  { deep: true, immediate: true }
)
</script>
