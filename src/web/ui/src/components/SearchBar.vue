<template>
  <div
    ref="rootRef"
    class="w-full md:relative"
    :class="{ 'search-expanded': expanded }"
  >
    <div ref="fieldRef" class="relative w-full">
      <input
        ref="inputRef"
        :value="localQuery"
        :placeholder="placeholder || t('search_bar_placeholder')"
        :autofocus="autofocus"
        class="input rounded-md pr-16"
        :class="compact ? 'py-2 text-sm' : 'py-3 text-sm'"
        @focus="openPanel"
        @input="onInput"
        @keydown.enter.prevent="submitSearch"
      />
      <button
        v-if="localQuery"
        type="button"
        class="absolute right-9 top-1/2 -translate-y-1/2 text-muted hover:text-primary"
        :aria-label="t('search_bar_clear')"
        @click="clearQuery"
      >
        <X class="h-4 w-4" />
      </button>
      <button
        type="button"
        class="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1 text-muted hover:bg-surface-100 hover:text-primary"
        :aria-label="t('page_search')"
        @click="submitSearch"
      >
        <Search class="h-4 w-4" />
      </button>
    </div>

    <div v-if="inlineScopeSelector" class="mt-2 flex flex-wrap items-center gap-1">
      <button
        v-for="option in scopeOptions"
        :key="`inline-${option.value}`"
        type="button"
        class="rounded-md px-2.5 py-1 text-xs font-medium transition-colors min-h-[44px] sm:min-h-0"
        :class="localScope === option.value ? 'bg-brand-500 text-white' : 'text-muted hover:bg-surface-100 hover:text-primary'"
        @mousedown.prevent
        @click="setScope(option.value)"
      >
        {{ option.label }}
      </button>
    </div>

    <div
      v-if="showPanel"
      class="absolute inset-x-0 top-full z-[140] overflow-hidden border-y border-surface-200 bg-surface shadow-xl md:inset-x-auto md:mt-2 md:w-full md:rounded-md md:border-x"
    >
      <div class="grid grid-cols-4 gap-1 border-b border-surface-200 p-2 md:flex md:flex-wrap md:items-center">
        <button
          v-for="option in scopeOptions"
          :key="option.value"
          type="button"
          class="rounded-md px-1 py-1 text-center text-xs font-medium transition-colors md:px-2.5"
          :class="localScope === option.value ? 'bg-brand-500 text-white' : 'text-muted hover:bg-surface-100 hover:text-primary'"
          @mousedown.prevent
          @click="setScope(option.value)"
        >
          {{ option.label }}
        </button>
      </div>

      <div class="max-h-80 overflow-y-auto p-1.5">
        <p v-if="!trimmedQuery" class="px-2 py-2 text-xs text-muted">{{ t('search_bar_start_typing') }}</p>
        <p v-else-if="loadingPreview" class="px-2 py-2 text-xs text-muted">{{ t('common_searching') }}</p>
        <p v-else-if="!previewItems.length" class="px-2 py-2 text-xs text-muted">{{ t('search_bar_no_results') }}</p>
        <button
          v-for="(item, index) in previewItems"
          :key="previewKey(item, index)"
          type="button"
          class="block w-full rounded-md px-2 py-2 text-left hover:bg-surface-100"
          @click="selectPreview(item)"
        >
          <UserRowCompact v-if="item.kind === 'user'" :user="item" />
          <PersonRowCompact v-else-if="item.kind === 'person'" :person="item" />
          <AniListPreviewRow v-else-if="item.kind === 'anilist'" :item="item" />
          <SearchMediaPreviewRow v-else :item="item" />
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useCleanupOnUnmount } from '@/composables/useCleanupOnUnmount'
import { useI18n } from '@/i18n'
import { onClickOutside } from '@vueuse/core'
import { Search, X } from '@lucide/vue'
import { authAPI, mediaAPI } from '@/api'
import { MEDIA_TYPE } from '@/constants/tracking'
import SearchMediaPreviewRow from '@/components/SearchMediaPreviewRow.vue'
import UserRowCompact from '@/components/UserRowCompact.vue'
import PersonRowCompact from '@/components/PersonRowCompact.vue'
import AniListPreviewRow from '@/components/AniListPreviewRow.vue'
import type { AniListMediaType, AniListSearchResult, MediaResult, PersonSearchResult, UserCard } from '@/types/api'

type SearchScope = 'all' | 'movies' | 'shows' | 'anime' | 'manga' | 'users' | 'people'
type SearchSubmit = { query: string; scope: SearchScope }
type SearchMediaPreview = MediaResult & { kind?: undefined; poster_url?: string | null }
type SearchUserPreview = UserCard & { kind: 'user' }
type SearchPersonPreview = PersonSearchResult & { kind: 'person' }
type SearchAniListPreview = AniListSearchResult & { kind: 'anilist' }
type SearchPreviewItem = SearchMediaPreview | SearchUserPreview | SearchPersonPreview | SearchAniListPreview

const props = withDefaults(defineProps<{
  modelValue?: string
  scope?: SearchScope
  placeholder?: string
  autofocus?: boolean
  compact?: boolean
  enablePreview?: boolean
  inlineScopeSelector?: boolean
  submitOnClear?: boolean
  maxPreviewResults?: number
}>(), {
  modelValue: '', scope: 'all', placeholder: '', autofocus: false,
  compact: false, enablePreview: true, inlineScopeSelector: false, submitOnClear: false, maxPreviewResults: 10,
})

const emit = defineEmits<{
  'update:modelValue': [value: string]
  'update:scope': [value: SearchScope]
  submit: [payload: SearchSubmit]
  'select-preview': [item: SearchPreviewItem]
}>()

const { t } = useI18n()
const rootRef = ref<HTMLElement | null>(null)
const inputRef = ref<HTMLInputElement | null>(null)
const fieldRef = ref<HTMLElement | null>(null)
const localQuery = ref<string>(props.modelValue)
const localScope = ref<SearchScope>(props.scope)
const panelOpen = ref<boolean>(false)
const expanded = ref<boolean>(false)
let collapsedRect: { left: number; right: number } | null = null
const loadingPreview = ref<boolean>(false)
const previewItems = ref<SearchPreviewItem[]>([])
let debounceTimer: ReturnType<typeof setTimeout> | undefined
let anilistTimer: ReturnType<typeof setTimeout> | undefined
useCleanupOnUnmount(() => {
  clearTimeout(debounceTimer)
  clearTimeout(anilistTimer)
})
let requestId = 0
const ANILIST_EXTRA_DELAY_MS = 400
const ALL_SCOPE_ANILIST_PREVIEW = 3

const scopeOptions = computed<{ label: string; value: SearchScope }[]>(() => [
  { label: t('person_filter_all'), value: 'all' },
  { label: t('person_filter_movies'), value: 'movies' },
  { label: t('search_scope_shows'), value: 'shows' },
  { label: t('anilist_type_anime'), value: 'anime' },
  { label: t('anilist_type_manga'), value: 'manga' },
  { label: t('search_scope_people'), value: 'people' },
  { label: t('search_scope_users'), value: 'users' },
])

const trimmedQuery = computed(() => localQuery.value.trim())
const shouldLoadPreview = computed(() => props.enablePreview && !props.inlineScopeSelector)
const showPanel = computed(() => !props.inlineScopeSelector && panelOpen.value)

watch(() => props.modelValue, (value) => {
  if (value !== localQuery.value) {
    localQuery.value = value || ''
  }
})

watch(() => props.scope, (value) => {
  if (value && value !== localScope.value) {
    localScope.value = value
  }
})

onClickOutside(rootRef, () => {
  closePanel()
})

function openPanel() {
  if (props.inlineScopeSelector) {
    return
  }
  if (panelOpen.value) {
    return
  }
  panelOpen.value = true
  debouncedPreview()
  if (!expanded.value) {
    collapsedRect = measureField()
    expanded.value = true
    void nextTick(() => {
      const animations = collapsedRect ? animateField(collapsedRect, 'normal') : []
      void settle(animations).then(() => animations.forEach((animation) => animation.cancel()))
    })
  }
}

function closePanel() {
  panelOpen.value = false
  if (!expanded.value) {
    return
  }
  const animations = collapsedRect ? animateField(collapsedRect, 'reverse') : []
  void settle(animations).then(async () => {
    if (!panelOpen.value) {
      expanded.value = false
      await nextTick()
    }
    animations.forEach((animation) => animation.cancel())
  })
}

function settle(animations: Animation[]) {
  return Promise.all(animations.map((animation) => animation.finished)).catch(() => undefined)
}

function measureField() {
  if (!rootRef.value) return null
  const rect = rootRef.value.getBoundingClientRect()
  return { left: rect.left, right: document.documentElement.clientWidth - rect.right }
}

function animateField({ left, right }: { left: number; right: number }, direction: PlaybackDirection) {
  if (!window.matchMedia('(max-width: 767px) and (prefers-reduced-motion: no-preference)').matches) return []
  const options = { duration: 200, easing: 'ease-out', direction, fill: 'forwards' as const }
  const field = fieldRef.value?.animate(
    [{ marginLeft: `${left - 16}px`, marginRight: `${right - 16}px` }, { marginLeft: '0px', marginRight: '0px' }],
    options,
  )
  return field ? [field] : []
}

function onInput(event: Event) {
  localQuery.value = (event.target as HTMLInputElement).value
  emit('update:modelValue', localQuery.value)
  if (shouldLoadPreview.value) {
    debouncedPreview()
  }
}

function setScope(scope: SearchScope) {
  localScope.value = scope
  emit('update:scope', scope)
  nextTick(() => {
    if (inputRef.value) {
      inputRef.value.focus()
    }
  })
  if (shouldLoadPreview.value) {
    debouncedPreview()
  }
}

function resetQuery() {
  localQuery.value = ''
  emit('update:modelValue', '')
  cancelPreview()
  previewItems.value = []
  loadingPreview.value = false
}

function clearQuery() {
  resetQuery()
  if (props.submitOnClear) {
    emit('submit', {
      query: '',
      scope: localScope.value,
    })
  }
}

function submitSearch() {
  emit('submit', {
    query: localQuery.value.trim(),
    scope: localScope.value,
  })
  closePanel()
}

function selectPreview(item: SearchPreviewItem) {
  resetQuery()
  emit('select-preview', item)
  closePanel()
}

defineExpose({ selectPreview })

function previewKey(item: SearchPreviewItem, index: number): string {
  if (item.kind === 'user') {
    return `user-${item.id || item.username || index}`
  }
  if (item.kind === 'person') {
    return `person-${item.id || index}`
  }
  if (item.kind === 'anilist') {
    return `anilist-${item.anilist_id}`
  }
  return `${item.media_type || 'movie'}-${item.id || index}`
}

/** Drops the pending timers and ignores the answers still on their way. */
function cancelPreview() {
  clearTimeout(debounceTimer)
  clearTimeout(anilistTimer)
  requestId += 1
}

function debouncedPreview() {
  cancelPreview()
  debounceTimer = setTimeout(loadPreview, 300)
}

/** AniList has a low request limit, so it waits for a longer pause than the other sources. */
function scheduleAniListPreview(query: string, types: AniListMediaType[], currentRequestId: number, limit: number) {
  anilistTimer = setTimeout(async () => {
    const responses = await Promise.all(types.map((type) => mediaAPI.searchAniList(query, type, 1).catch(() => null)))
    if (currentRequestId !== requestId) return
    const rows = responses.flatMap((response) => (response?.results || []).slice(0, limit))
    previewItems.value = [...previewItems.value, ...rows.map((row) => ({ ...row, kind: 'anilist' as const }))]
    loadingPreview.value = false
  }, ANILIST_EXTRA_DELAY_MS)
}

function scopeToMediaType(scope: SearchScope): 'movie' | 'tv' | 'multi' {
  if (scope === 'movies') return MEDIA_TYPE.MOVIE
  if (scope === 'shows') return MEDIA_TYPE.TV
  return 'multi'
}

async function loadPreview() {
  const query = trimmedQuery.value
  const currentRequestId = ++requestId
  if (!shouldLoadPreview.value || !query) {
    previewItems.value = []
    loadingPreview.value = false
    return
  }

  loadingPreview.value = true
  let waitingForAniList = false

  try {
    if (localScope.value === 'users') {
      if (query.length < 3) {
        previewItems.value = []
        return
      }
      const users = await authAPI.searchUsers(query)
      if (currentRequestId !== requestId) return
      previewItems.value = users.slice(0, props.maxPreviewResults).map((row) => ({
        ...row,
        kind: 'user',
      }))
      return
    }

    if (localScope.value === 'people') {
      if (query.length < 3) {
        previewItems.value = []
        return
      }
      const people = await mediaAPI.searchPeople(query, 1)
      if (currentRequestId !== requestId) return
      previewItems.value = (people?.results || []).slice(0, props.maxPreviewResults).map((row) => ({
        ...row,
        kind: 'person',
      }))
      return
    }

    if (localScope.value === 'anime' || localScope.value === 'manga') {
      previewItems.value = []
      waitingForAniList = true
      scheduleAniListPreview(query, [localScope.value], currentRequestId, props.maxPreviewResults)
      return
    }

    const response = await mediaAPI.search(query, scopeToMediaType(localScope.value), 1)
    if (currentRequestId !== requestId) return

    const typedMediaType = localScope.value === 'movies'
      ? MEDIA_TYPE.MOVIE
      : localScope.value === 'shows'
        ? MEDIA_TYPE.TV
        : null

    const rows = (response?.results || [])
      .filter((row): row is SearchMediaPreview => {
        if (typedMediaType) {
          return row.media_type === typedMediaType
        }
        return row.media_type === MEDIA_TYPE.MOVIE || row.media_type === MEDIA_TYPE.TV
      })
      .map((row) => ({
        ...row,
        media_type: typedMediaType || row.media_type || MEDIA_TYPE.MOVIE,
      }))
      .slice(0, props.maxPreviewResults)

    previewItems.value = rows
    if (localScope.value === 'all') {
      // With nothing to show yet, keep saying "Searching" until AniList answers.
      waitingForAniList = !rows.length
      scheduleAniListPreview(query, ['anime', 'manga'], currentRequestId, ALL_SCOPE_ANILIST_PREVIEW)
    }
  } finally {
    if (currentRequestId === requestId && !waitingForAniList) {
      loadingPreview.value = false
    }
  }
}
</script>

<style scoped>
@media (max-width: 767px) {
  .search-expanded {
    position: absolute;
    inset: 0 0 auto;
    z-index: 141;
    display: flex;
    align-items: center;
    height: 3.5rem;
    padding-inline: 1rem;
    background: var(--bg-surface);
  }
}
</style>
