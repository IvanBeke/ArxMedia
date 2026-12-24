<template>
  <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
    <h1 class="font-display text-2xl text-primary font-semibold mb-6">{{ pageTitle }}</h1>

    <Transition name="fade">
      <div v-if="quickActionError" class="mb-4 px-3 py-2 bg-red-500/10 border border-red-500/20 text-red-400 rounded-md text-sm">
        {{ quickActionError }}
      </div>
    </Transition>

    <div class="mb-6">
      <SearchBar
        :model-value="query"
        :scope="activeScope"
        :autofocus="true"
        :enable-preview="false"
        :inline-scope-selector="true"
        :submit-on-clear="true"
        @update:scope="setScope"
        @submit="onSearchSubmit"
      />
    </div>

    <!-- Loading -->
    <div v-if="loading || (allAniListLoading && !results.length)" class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
      <div v-for="n in 10" :key="n" class="aspect-[2/3] rounded-md skeleton"></div>
    </div>

    <!-- Results -->
    <UserList
      v-else-if="isUserScope && userResults.length"
      :users="userResults"
      :followers-label="t('profile_followers_count_label')"
      :following-label="t('profile_following_count_label')"
    />

    <template v-else-if="anilistScope && query">
      <p v-if="anilistError" role="alert" class="card p-6 text-sm text-red-400">{{ anilistError }}</p>
      <div v-else-if="anilistResults.length">
        <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
          <AnimeMangaCard v-for="item in anilistResults" :key="item.anilist_id" :item="item" @error="showQuickActionError" />
        </div>
        <div v-if="currentPage > 1 || anilistHasNext" class="mt-8 flex justify-center gap-2">
          <button type="button" class="btn-ghost" :aria-label="t('pagination_previous')" :disabled="currentPage <= 1" @click="goToPage(currentPage - 1)">
            <ChevronLeft class="h-4 w-4" aria-hidden="true" />
          </button>
          <button type="button" class="btn-ghost" :aria-label="t('pagination_next')" :disabled="!anilistHasNext" @click="goToPage(currentPage + 1)">
            <ChevronRight class="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      </div>
      <div v-else class="text-center py-20 text-gray-500">
        <p class="text-lg">{{ t('search_view_no_results', { query }) }}</p>
      </div>
    </template>

    <div v-else-if="anilistScope" class="card p-6 text-sm text-muted">
      {{ t(anilistScope === 'anime' ? 'search_view_anime_hint' : 'search_view_manga_hint') }}
    </div>

    <div v-else-if="results.length || peopleResults.length">
      <PeopleList
        v-if="isPeopleScope"
        :people="peopleResults"
      />
      <div v-else class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
        <MediaCard
          v-for="item in results"
          :key="`${item.media_type}-${item.id}`"
          :item="item"
          :media-type="item.media_type || MEDIA_TYPE.MOVIE"
          @error="showQuickActionError"
        />
      </div>

      <PaginationControls
        v-if="totalPages > 1"
        :count="totalResults"
        :page="currentPage"
        :loaded-count="results.length"
        :max-visible-pages="10"
        :disabled="loading"
        @go="goToPage"
      />
    </div>

    <!-- Empty state -->
    <div v-else-if="query && !loading && !allAniListLoading && !allAniListGroups.length" class="text-center py-20 text-gray-500">
      <p class="text-lg">{{ t('search_view_no_results', { query }) }}</p>
    </div>

    <!-- Default state -->
    <div v-else-if="!query && !isUserScope && !isPeopleScope">
      <div class="flex flex-wrap items-center justify-between gap-3 mb-4">
        <h2 class="section-title">{{ t('search_view_trending_title') }}</h2>
        <div
          class="flex items-center rounded-lg border border-surface-300 bg-surface-100/60 p-0.5"
          role="group"
          :aria-label="t('search_view_trending_window')"
        >
          <button
            v-for="option in trendingWindowOptions"
            :key="option.value"
            type="button"
            class="px-3 py-1 text-sm rounded-md transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 disabled:cursor-not-allowed disabled:opacity-60"
            :class="trendingWindow === option.value ? 'bg-brand-500 text-white shadow-sm' : 'text-muted hover:text-primary'"
            :aria-pressed="trendingWindow === option.value"
            :disabled="loadingDefault"
            @click="setTrendingWindow(option.value)"
          >
            {{ option.label }}
          </button>
        </div>
      </div>
      <div v-if="loadingDefault" class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
        <div v-for="n in 10" :key="n" class="aspect-[2/3] rounded-md skeleton"></div>
      </div>
      <p v-else-if="trendingError" class="card p-6 text-sm text-muted">{{ t('search_view_trending_unavailable') }}</p>
      <div v-else class="space-y-8">
        <div v-if="(activeFilter === 'multi' || activeFilter === MEDIA_TYPE.MOVIE) && trendingMovies.length">
          <h3 class="section-title mb-4">{{ t('history_filter_movies') }}</h3>
          <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
            <MediaCard
              v-for="item in trendingMovies"
              :key="`movie-${item.id}`"
              :item="item"
              :media-type="MEDIA_TYPE.MOVIE"
              @error="showQuickActionError"
            />
          </div>
        </div>

        <div v-if="(activeFilter === 'multi' || activeFilter === MEDIA_TYPE.TV) && trendingTvShows.length">
          <h3 class="section-title mb-4">{{ t('person_filter_tv') }}</h3>
          <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
            <MediaCard
              v-for="item in trendingTvShows"
              :key="`tv-${item.id}`"
              :item="item"
              :media-type="MEDIA_TYPE.TV"
              @error="showQuickActionError"
            />
          </div>
        </div>
      </div>
    </div>

    <div v-else-if="!query && isUserScope" class="card p-6 text-sm text-muted">
      {{ t('search_view_users_hint') }}
    </div>

    <div v-else-if="!query && isPeopleScope" class="card p-6 text-sm text-muted">
      {{ t('search_view_people_hint') }}
    </div>

    <!-- Anime and manga groups of the All scope -->
    <template v-if="!loading && query && activeScope === SCOPE_VALUE.ALL">
      <section v-for="group in allAniListGroups" :key="group.type" class="mt-8">
        <div class="flex items-center justify-between gap-3 mb-4">
          <h2 class="section-title">{{ t(`anilist_type_${group.type}`) }}</h2>
          <button type="button" class="text-sm text-brand-400 hover:text-brand-300" :data-testid="`view-all-${group.type}`" @click="setScope(group.type)">
            {{ t('search_view_view_all') }}
          </button>
        </div>
        <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
          <AnimeMangaCard v-for="item in group.items" :key="item.anilist_id" :item="item" @error="showQuickActionError" />
        </div>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { authAPI, mediaAPI } from '@/api'
import MediaCard from '@/components/MediaCard.vue'
import SearchBar from '@/components/SearchBar.vue'
import UserList from '@/components/UserList.vue'
import PeopleList from '@/components/PeopleList.vue'
import PaginationControls from '@/components/PaginationControls.vue'
import AnimeMangaCard from '@/components/AnimeMangaCard.vue'
import { getApiErrorMessage } from '@/utils/errors'
import { useAuthStore } from '@/stores/auth'
import { MEDIA_TYPE } from '@/constants/tracking'
import { useI18n } from '@/i18n'
import { useFlashMessages } from '@/composables/useFlashMessages'
import { useLatestRequest } from '@/composables/useLatestRequest'
import { usePageTitle } from '@/composables/usePageTitle'
import { toRouteQuery } from '@/utils/pagination'
import type { AniListSearchResult, MediaResult, MediaType, PersonSearchResult, QueryParams, UserCard } from '@/types/api'

const SCOPE_VALUE = {
  ALL: 'all',
  MOVIES: 'movies',
  SHOWS: 'shows',
  ANIME: 'anime',
  MANGA: 'manga',
  USERS: 'users',
  PEOPLE: 'people',
} as const
type SearchScope = (typeof SCOPE_VALUE)[keyof typeof SCOPE_VALUE]
type SearchFilter = MediaType | 'multi'
type SearchSubmit = { query: string; scope: SearchScope }
type TrendingWindow = 'day' | 'week'

const route = useRoute()
const router = useRouter()
const query = ref('')
const results = ref<MediaResult[]>([])
const userResults = ref<UserCard[]>([])
const peopleResults = ref<PersonSearchResult[]>([])
const trendingMovies = ref<MediaResult[]>([])
const trendingTvShows = ref<MediaResult[]>([])
const loading = ref(false)
const loadingDefault = ref(true)
const trendingError = ref(false)
const trendingWindow = ref<TrendingWindow>('week')
const activeFilter = ref<SearchFilter>('multi')
const currentPage = ref(1)
const totalPages = ref(1)
const totalResults = ref(0)
const { errorMsg: quickActionError, showError: showQuickActionError } = useFlashMessages()
const auth = useAuthStore()
const { t } = useI18n()
const trendingWindowOptions = computed<{ value: TrendingWindow; label: string }[]>(() => [
  { value: 'day', label: t('calendar_today') },
  { value: 'week', label: t('search_view_this_week') },
])

const activeScope = ref<SearchScope>(SCOPE_VALUE.ALL)
const isUserScope = ref(false)
const isPeopleScope = ref(false)
const anilistScope = computed(() => (activeScope.value === SCOPE_VALUE.ANIME || activeScope.value === SCOPE_VALUE.MANGA ? activeScope.value : null))
const anilistResults = ref<AniListSearchResult[]>([])
const anilistHasNext = ref(false)
const anilistError = ref('')
const allAniListGroups = ref<{ type: 'anime' | 'manga'; items: AniListSearchResult[] }[]>([])
const allAniListLoading = ref(false)
const ALL_SCOPE_ANILIST_RESULTS = 6

/** The All scope shows a few titles of each type; a failed type is left out so the rest still shows. */
async function searchAllAniList(searchQuery: string, signal: AbortSignal) {
  allAniListLoading.value = true
  const types = [SCOPE_VALUE.ANIME, SCOPE_VALUE.MANGA] as const
  const groups = await Promise.all(types.map(async (type) => {
    const data = await mediaAPI.searchAniList(searchQuery, type, 1).catch(() => null)
    return { type, items: (data?.results ?? []).slice(0, ALL_SCOPE_ANILIST_RESULTS) }
  }))
  if (signal.aborted) return
  allAniListGroups.value = groups.filter((group) => group.items.length)
  allAniListLoading.value = false
}
const pageTitle = computed(() => (query.value.trim() ? t('page_search') : t('nav_discover')))
const documentTitle = computed(() => (query.value.trim() ? `${pageTitle.value}: ${query.value.trim()}` : pageTitle.value))
usePageTitle(documentTitle)
const latestSearch = useLatestRequest()

async function doSearch({ page = 1 }: { page?: number } = {}) {
  const signal = latestSearch.next()
  allAniListGroups.value = []
  allAniListLoading.value = false
  const trimmedQuery = query.value.trim()
  if (!trimmedQuery) {
    loading.value = false
    results.value = []
    userResults.value = []
    peopleResults.value = []
    totalResults.value = 0
    totalPages.value = 1
    currentPage.value = 1
    return
  }

  loading.value = true
  anilistResults.value = []
  anilistHasNext.value = false
  anilistError.value = ''
  try {
    if (anilistScope.value) {
      results.value = []
      userResults.value = []
      peopleResults.value = []
      try {
        const data = await mediaAPI.searchAniList(trimmedQuery, anilistScope.value, page)
        if (signal.aborted) return
        anilistResults.value = data.results
        anilistHasNext.value = data.has_next
        currentPage.value = data.page
      } catch (error) {
        if (signal.aborted) return
        anilistError.value = getApiErrorMessage(error, t('anilist_load_failed'))
      }
      return
    }

    if (isUserScope.value) {
      if (trimmedQuery.length < 3) {
        userResults.value = []
        totalResults.value = 0
        totalPages.value = 1
        return
      }
      const users = await authAPI.searchUsers(trimmedQuery)
      if (signal.aborted) return
      userResults.value = users
      results.value = []
      peopleResults.value = []
      return
    }

    if (isPeopleScope.value) {
      if (trimmedQuery.length < 3) {
        peopleResults.value = []
        totalResults.value = 0
        totalPages.value = 1
        return
      }
      const peopleData = await mediaAPI.searchPeople(trimmedQuery, page)
      if (signal.aborted) return
      peopleResults.value = peopleData?.results || []
      results.value = []
      userResults.value = []
      totalPages.value = Number.isFinite(peopleData?.total_pages) ? Math.max(1, peopleData.total_pages) : 1
      totalResults.value = Number.isFinite(peopleData?.total_results) ? peopleData.total_results : peopleResults.value.length
      currentPage.value = Number.isFinite(peopleData?.page) ? Math.min(peopleData.page, totalPages.value) : Math.min(page, totalPages.value)
      return
    }

    if (activeScope.value === SCOPE_VALUE.ALL && page === 1) void searchAllAniList(trimmedQuery, signal)

    const data = await mediaAPI.search(trimmedQuery, activeFilter.value, page)
    if (data && !signal.aborted) {
      const type = activeFilter.value
      const typedRows = (data.results || [])
        .filter((row) => {
          if (type === 'multi') {
            return row.media_type === MEDIA_TYPE.MOVIE || row.media_type === MEDIA_TYPE.TV
          }
          return true
        })
        .map((row) => ({
          ...row,
          media_type: type === 'multi' ? (row.media_type || MEDIA_TYPE.MOVIE) : type,
        }))

      results.value = typedRows
      totalPages.value = Number.isFinite(data.total_pages) ? Math.max(1, data.total_pages) : 1
      totalResults.value = Number.isFinite(data.total_results) ? data.total_results : typedRows.length
      currentPage.value = Number.isFinite(data.page) ? Math.min(data.page, totalPages.value) : Math.min(page, totalPages.value)
      userResults.value = []
      peopleResults.value = []
    }
  } catch (error) {
    if (!signal.aborted) throw error
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

function mapScopeToFilter(scope: SearchScope): SearchFilter {
  if (scope === SCOPE_VALUE.MOVIES) return MEDIA_TYPE.MOVIE
  if (scope === SCOPE_VALUE.SHOWS) return MEDIA_TYPE.TV
  return 'multi'
}

function mapFilterToScope(value: unknown): SearchScope {
  if (value === MEDIA_TYPE.MOVIE) return SCOPE_VALUE.MOVIES
  if (value === MEDIA_TYPE.TV) return SCOPE_VALUE.SHOWS
  if (value === 'anime') return SCOPE_VALUE.ANIME
  if (value === 'manga') return SCOPE_VALUE.MANGA
  if (value === 'users') return SCOPE_VALUE.USERS
  if (value === 'people') return SCOPE_VALUE.PEOPLE
  return SCOPE_VALUE.ALL
}

function applyScope(scope: SearchScope) {
  activeScope.value = scope
  isUserScope.value = scope === SCOPE_VALUE.USERS
  isPeopleScope.value = scope === SCOPE_VALUE.PEOPLE
  activeFilter.value = isUserScope.value || isPeopleScope.value ? 'multi' : mapScopeToFilter(scope)
}

function buildSearchQuery(scope: SearchScope, rawQuery: string, page = 1): QueryParams {
  const namedScopes: SearchScope[] = [SCOPE_VALUE.ANIME, SCOPE_VALUE.MANGA, SCOPE_VALUE.USERS, SCOPE_VALUE.PEOPLE]
  const scopedValue = namedScopes.includes(scope) ? scope : mapScopeToFilter(scope)
  const trimmedQuery = String(rawQuery || '').trim()
  const searchQuery: QueryParams = {}

  if (trimmedQuery) {
    searchQuery.q = trimmedQuery
  }
  if (scope) {
    searchQuery.scope = scopedValue
  }
  if (trimmedQuery && page > 1) {
    searchQuery.page = String(page)
  }
  return searchQuery
}

function syncRouteFromState() {
  const nextQuery = buildSearchQuery(activeScope.value, query.value, currentPage.value)
  const currentScope = route.query.scope || route.query.type || 'all'
  const currentPageValue = String(route.query.page || '1')
  const currentSearchValue = String(route.query.q || '').trim()

  if (
    currentScope === (nextQuery.scope || 'all') &&
    currentSearchValue === (nextQuery.q || '') &&
    currentPageValue === String(nextQuery.page || '1')
  ) {
    return
  }

  router.push({ name: 'search', query: toRouteQuery(nextQuery) })
}

function goToPage(page: number) {
  if (!query.value.trim()) return
  currentPage.value = page
  doSearch({ page })
  syncRouteFromState()
}

function setScope(scope: SearchScope) {
  const nextPage = 1
  applyScope(scope)
  currentPage.value = nextPage
  doSearch({ page: nextPage })
  syncRouteFromState()
}

function onSearchSubmit({ query: nextQuery, scope }: SearchSubmit) {
  const nextPage = 1
  applyScope(scope)
  query.value = nextQuery
  currentPage.value = nextPage
  doSearch({ page: nextPage })
  syncRouteFromState()
}

watch(
  () => route.query,
  async (nextQuery) => {
    const nextScope = mapFilterToScope(nextQuery.scope || nextQuery.type || 'all')
    const nextValue = String(nextQuery.q || '').trim()
    const nextPage = Number.parseInt(String(nextQuery.page || '1'), 10) || 1
    const scopeChanged = activeScope.value !== nextScope
    const pageChanged = currentPage.value !== nextPage
    const queryChanged = query.value.trim() !== nextValue

    if (!scopeChanged && !pageChanged && !queryChanged) {
      return
    }

    applyScope(nextScope)
    query.value = nextValue
    currentPage.value = nextPage

    // An empty query still goes through, so it cancels the search in progress.
    await doSearch({ page: currentPage.value })
  },
  { immediate: true }
)

// The route watcher above applies the address and runs its search.
onMounted(loadTrending)

async function loadTrending() {
  loadingDefault.value = true
  trendingError.value = false
  try {
    const [moviesData, tvData] = await Promise.all([
      mediaAPI.trending(MEDIA_TYPE.MOVIE, trendingWindow.value),
      mediaAPI.trending(MEDIA_TYPE.TV, trendingWindow.value),
    ])
    trendingMovies.value = moviesData?.results?.slice(0, 10) || []
    trendingTvShows.value = tvData?.results?.slice(0, 10) || []
  } catch {
    trendingMovies.value = []
    trendingTvShows.value = []
    trendingError.value = true
  } finally {
    loadingDefault.value = false
  }
}

function setTrendingWindow(value: TrendingWindow) {
  if (loadingDefault.value || value === trendingWindow.value) return
  trendingWindow.value = value
  void loadTrending()
}
</script>
