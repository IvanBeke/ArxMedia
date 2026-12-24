<template>
  <div class="overflow-x-hidden">
    <FlashToast :messages="[{ text: successMsg, kind: 'success' }, { text: errorMsg, kind: 'error' }]" />

    <div v-if="failure" class="max-w-3xl mx-auto px-4 py-16">
      <p v-if="failure === 'not_found'" class="card p-6 text-sm text-muted">{{ t('anilist_not_found') }}</p>
      <LoadError v-else :message="t(failure === 'rate_limited' ? 'anilist_rate_limited' : 'anilist_load_failed')" @retry="load" />
    </div>

    <DetailHero
      v-else
      :backdrop-url="media?.banner_url"
      :backdrop-alt="media?.title"
      :poster-url="media?.cover_url"
      :poster-alt="media?.title"
      :loading="!media"
    >
      <template v-if="media" #eyebrow>
        <div class="flex flex-wrap gap-2 mb-3">
          <span v-for="genre in media.genres" :key="genre" class="badge bg-surface-200 text-secondary text-xs">{{ genre }}</span>
        </div>
      </template>
      <template v-if="media" #title>
        <h1 class="font-display text-3xl md:text-5xl text-primary font-semibold mb-1 break-words">{{ media.title }}</h1>
      </template>
      <template v-if="media" #meta>
        <p v-if="media.subtitle" class="hero-meta italic mb-2 break-words">{{ media.subtitle }}</p>
        <p class="hero-meta mb-3" data-testid="meta">{{ metaLine }}</p>
        <div v-if="media.mean_score" class="flex items-center gap-4 mb-1 text-sm" :title="t('anilist_mean_score')">
          <RatingBadge :value="media.mean_score / 10" out-of-ten />
        </div>
      </template>
      <template v-if="media" #description>
        <p v-if="media.description" class="mt-4 mb-4 max-w-2xl whitespace-pre-line break-words text-secondary leading-relaxed">{{ media.description }}</p>
      </template>
      <template v-if="media" #links>
        <ExternalLinks :anilist-url="media.anilist_url" :mal-url="media.mal_url" class="mb-4" />
      </template>
      <template v-if="media" #actions>
        <MediaActionsBar>
          <AnimeMangaStatusMenu
            :anilist-id="media.anilist_id"
            :media-type="media.media_type"
            :status="media.entry?.status ?? null"
            @changed="onStatusChanged"
            @error="showError"
          />
        </MediaActionsBar>
      </template>
    </DetailHero>

    <div v-if="media && !failure" class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-20">
      <MediaTabs v-model="activeTab" :tabs="tabs" />

      <div class="mt-6" role="tabpanel" :id="`tabpanel-${activeTab}`" :aria-labelledby="`tab-${activeTab}`">
        <div v-if="activeTab === 'overview'" class="grid md:grid-cols-3 gap-8">
          <div class="md:col-span-2 space-y-6 min-w-0">
            <div v-if="media.staff.length" class="min-w-0" data-testid="staff-highlights">
              <p class="text-gray-500 text-xs mb-2">{{ t('anilist_staff_highlights') }}</p>
              <div class="flex flex-wrap gap-x-4 gap-y-1 text-sm">
                <div v-for="person in media.staff.slice(0, 6)" :key="`${person.id}-${person.role}`" class="text-gray-400 max-w-full break-words">
                  <span class="text-gray-500">{{ person.role }}: </span>
                  <a :href="person.url" target="_blank" rel="noopener noreferrer" class="text-secondary hover:text-brand-400 transition-colors">{{ person.name }}</a>
                </div>
              </div>
            </div>
            <dl v-if="media.entry" class="card grid grid-cols-2 sm:grid-cols-3 gap-4 p-4 text-sm" data-testid="imported">
              <div v-for="field in importedFields" :key="field.label">
                <dt class="text-muted">{{ field.label }}</dt>
                <dd class="text-primary">{{ field.value }}</dd>
              </div>
            </dl>

            <div v-if="characters.length">
              <h3 class="text-primary font-medium mb-3">{{ t('anilist_top_characters') }}</h3>
              <AniListPeopleGrid :people="characters.slice(0, 8)" />
              <button v-if="characters.length > 8" type="button" class="mt-3 text-sm text-brand-400 hover:text-brand-300" @click="activeTab = 'characters'">
                {{ t('anilist_view_all_characters') }}
              </button>
            </div>
          </div>

          <div class="space-y-4 min-w-0">
            <div class="card p-4">
              <p class="text-xs text-gray-500 uppercase tracking-wider mb-2">{{ t('movie_details') }}</p>
              <dl class="text-sm space-y-1.5">
                <div v-for="field in detailFields" :key="field.label" class="flex justify-between gap-2">
                  <dt class="text-muted shrink-0">{{ field.label }}</dt>
                  <dd class="text-secondary truncate min-w-0 max-w-[60%]">{{ field.value || '—' }}</dd>
                </div>
              </dl>
            </div>
            <MetadataRefreshCard
              :label="t('anilist_update_metadata')"
              :updated-at="formatUpdatedAtLabel(media.synced_at)"
              :refreshing="refreshingMetadata"
              @refresh="refreshMetadata"
            />
          </div>
        </div>

        <template v-else-if="activeTab === 'characters'">
          <template v-if="characters.length">
            <h3 class="text-primary font-medium mb-3">{{ t('anilist_characters') }}</h3>
            <AniListPeopleGrid :people="characters" />
          </template>
          <div v-if="staff.length" class="mt-8">
            <h3 class="text-primary font-medium mb-3">{{ t('anilist_staff') }}</h3>
            <AniListPeopleGrid :people="staff" />
          </div>
        </template>

        <div v-else class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
          <template v-if="activeTab === 'relations'">
            <AnimeMangaCard v-for="item in media.relations" :key="item.anilist_id" :item="item" :relation-type="item.relation_type" @error="showError" />
          </template>
          <template v-else>
            <AnimeMangaCard v-for="item in media.recommendations" :key="item.anilist_id" :item="item" @error="showError" />
          </template>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { mediaAPI } from '@/api'
import AniListPeopleGrid from '@/components/AniListPeopleGrid.vue'
import AnimeMangaCard from '@/components/AnimeMangaCard.vue'
import AnimeMangaStatusMenu from '@/components/AnimeMangaStatusMenu.vue'
import DetailHero from '@/components/DetailHero.vue'
import ExternalLinks from '@/components/ExternalLinks.vue'
import FlashToast from '@/components/FlashToast.vue'
import LoadError from '@/components/LoadError.vue'
import MediaActionsBar from '@/components/MediaActionsBar.vue'
import MediaTabs, { type MediaTab } from '@/components/MediaTabs.vue'
import MetadataRefreshCard from '@/components/MetadataRefreshCard.vue'
import RatingBadge from '@/components/RatingBadge.vue'
import { useFlashMessages } from '@/composables/useFlashMessages'
import { isAbortError, useLatestRequest } from '@/composables/useLatestRequest'
import { usePageTitle } from '@/composables/usePageTitle'
import { formatDateByLocale, useI18n, type MessageKey } from '@/i18n'
import { anilistFormatLabel } from '@/utils/animeManga'
import { getApiErrorMessage } from '@/utils/errors'
import { formatUpdatedAtLabel } from '@/utils/mediaStatus'
import type { AniListDetail, AnimeMangaEntry, ApiError } from '@/types/api'

const releaseStatusKeys: Record<string, MessageKey> = {
  FINISHED: 'anilist_release_finished',
  RELEASING: 'anilist_release_releasing',
  NOT_YET_RELEASED: 'anilist_release_not_yet_released',
  CANCELLED: 'anilist_release_cancelled',
  HIATUS: 'anilist_release_hiatus',
}
const seasonKeys: Record<string, MessageKey> = {
  WINTER: 'anilist_season_winter',
  SPRING: 'anilist_season_spring',
  SUMMER: 'anilist_season_summer',
  FALL: 'anilist_season_fall',
}

const characterRoleKeys: Record<string, MessageKey> = {
  MAIN: 'anilist_role_main',
  SUPPORTING: 'anilist_role_supporting',
  BACKGROUND: 'anilist_role_background',
}
const sourceKeys: Record<string, MessageKey> = {
  ORIGINAL: 'anilist_source_original',
  MANGA: 'anilist_type_manga',
  ANIME: 'anilist_type_anime',
  LIGHT_NOVEL: 'anilist_format_novel',
  VISUAL_NOVEL: 'anilist_source_visual_novel',
  VIDEO_GAME: 'anilist_source_video_game',
  GAME: 'anilist_source_game',
  NOVEL: 'anilist_source_novel',
  WEB_NOVEL: 'anilist_source_web_novel',
  DOUJINSHI: 'anilist_source_doujinshi',
  LIVE_ACTION: 'anilist_source_live_action',
  COMIC: 'anilist_source_comic',
  MULTIMEDIA_PROJECT: 'anilist_source_multimedia',
  PICTURE_BOOK: 'anilist_source_picture_book',
  OTHER: 'anilist_relation_other',
}

const route = useRoute()
const { t } = useI18n()
const media = ref<AniListDetail | null>(null)
const failure = ref<'' | 'not_found' | 'rate_limited' | 'error'>('')
const { successMsg, errorMsg, showSuccess, showError } = useFlashMessages()
const latestRequest = useLatestRequest()
const refreshingMetadata = ref(false)
const activeTab = ref('overview')
usePageTitle(() => media.value?.title)

const characters = computed(() => (media.value?.characters ?? []).map((person) => {
  const roleKey = characterRoleKeys[person.role]
  return { ...person, lines: [person.voice_actor, roleKey ? t(roleKey) : ''].filter(Boolean) }
}))
const staff = computed(() => (media.value?.staff ?? []).map((person) => ({ ...person, lines: [person.role] })))

const tabs = computed<MediaTab[]>(() => [
  { id: 'overview', label: t('tabs_overview') },
  ...(characters.value.length || staff.value.length ? [{ id: 'characters', label: t('anilist_characters') }] : []),
  ...(media.value?.relations.length ? [{ id: 'relations', label: t('anilist_relations') }] : []),
  ...(media.value?.recommendations.length ? [{ id: 'more', label: t('tabs_more') }] : []),
])

const info = computed(() => {
  const value = media.value
  if (!value) return null
  const releaseKey = releaseStatusKeys[value.status]
  const seasonKey = seasonKeys[value.season]
  return {
    format: anilistFormatLabel(value.format, value.media_type, t),
    status: releaseKey ? t(releaseKey) : '',
    season: [seasonKey ? t(seasonKey) : '', value.season_year || value.year].filter(Boolean).join(' '),
    runtime: value.duration ? t('episode_runtime_minutes', { minutes: value.duration }) : '',
  }
})

const metaLine = computed(() => {
  const value = media.value
  if (!value || !info.value) return ''
  const { format, status, season, runtime } = info.value
  const parts = [format, status, season]
  if (value.media_type === 'anime') {
    if (value.episodes) parts.push(t('anilist_episodes_count', { count: value.episodes }))
    parts.push(runtime)
  } else {
    if (value.chapters) parts.push(t('anilist_chapters_count', { count: value.chapters }))
    if (value.volumes) parts.push(t('anilist_volumes_count', { count: value.volumes }))
  }
  return parts.filter(Boolean).join(' · ')
})

const detailFields = computed(() => {
  const value = media.value
  if (!value || !info.value) return []
  const { format, status, season, runtime } = info.value
  return [
    { label: t('anilist_format'), value: format },
    { label: t('movie_status'), value: status },
    { label: t('anilist_season'), value: season },
    ...(value.media_type === 'anime'
      ? [{ label: t('tabs_episodes'), value: value.episodes }, { label: t('movie_runtime'), value: runtime }]
      : [{ label: t('anime_manga_chapters'), value: value.chapters }, { label: t('anime_manga_volumes'), value: value.volumes }]),
    ...(value.media_type === 'anime' ? [{ label: t('anilist_studios'), value: value.studios.join(', ') }] : []),
    { label: t('anilist_source'), value: sourceKeys[value.source] ? t(sourceKeys[value.source]!) : '' },
    { label: t('anilist_start_date'), value: formatDateByLocale(value.start_date) },
    { label: t('anilist_end_date'), value: formatDateByLocale(value.end_date) },
    { label: t('anilist_native_title'), value: value.native_title },
    { label: t('anilist_popularity'), value: value.popularity?.toLocaleString() },
  ]
})

const importedFields = computed(() => {
  const value = media.value
  const entry = value?.entry
  if (!value || !entry) return []
  const total = value.media_type === 'anime' ? value.episodes : value.chapters
  return [
    { label: t('anime_manga_progress'), value: `${entry.progress}/${total || '?'}` },
    ...(value.media_type === 'manga' ? [{ label: t('anime_manga_volumes'), value: `${entry.progress_volumes}/${value.volumes || '?'}` }] : []),
    { label: t('anime_manga_score'), value: entry.score ? `${entry.score}/10` : '—' },
    { label: t('filter_bar_sort_started_date'), value: formatDateByLocale(entry.started_on) || '—' },
    { label: t('anime_manga_sort_completed'), value: formatDateByLocale(entry.completed_on) || '—' },
  ]
})

function onStatusChanged(entry: AnimeMangaEntry | null) {
  if (media.value) media.value.entry = entry
  showSuccess(t(entry ? 'anime_manga_saved' : 'anime_manga_removed'))
}

async function refreshMetadata() {
  const id = media.value?.anilist_id
  if (!id || refreshingMetadata.value) return
  refreshingMetadata.value = true
  try {
    const refreshed = await mediaAPI.refreshAniList(id)
    if (media.value?.anilist_id !== id) return
    media.value = refreshed
    if (!tabs.value.some((tab) => tab.id === activeTab.value)) activeTab.value = 'overview'
    showSuccess(t('anilist_metadata_updated'))
  } catch (error) {
    const rateLimited = (error as ApiError).error_code === 'ANILIST_RATE_LIMITED'
    showError(rateLimited ? t('anilist_rate_limited') : getApiErrorMessage(error, t('movie_refresh_failed')))
  } finally {
    refreshingMetadata.value = false
  }
}

async function load() {
  const id = String(route.params.id ?? '')
  const signal = latestRequest.next()
  media.value = null
  failure.value = ''
  activeTab.value = 'overview'
  if (!id) return
  try {
    media.value = await mediaAPI.getAniList(id, { signal })
  } catch (error) {
    if (isAbortError(error)) return
    const { status, error_code: code } = error as ApiError
    if (status === 404) failure.value = 'not_found'
    else failure.value = code === 'ANILIST_RATE_LIMITED' ? 'rate_limited' : 'error'
  }
}

watch(() => route.params.id, load, { immediate: true })
</script>
