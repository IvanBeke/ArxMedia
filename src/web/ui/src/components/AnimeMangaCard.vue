<template>
  <MediaCardShell
    :poster-url="item.cover_url ?? ''"
    :poster-alt="item.title"
    :poster-link-to="anilistLink(item)"
    :poster-aria-label="t('card_open_title', { title: item.title })"
    :title-text="item.title"
  >
    <template #overlay-right>
      <div v-if="item.user_status" class="absolute top-2 right-2 flex items-center gap-1.5">
        <CardUserRating v-if="item.user_score" :value="item.user_score" size="xs" />
        <CardStatusBadge :status="ANIME_MANGA_BADGE_STATUSES[item.user_status]" :label="animeMangaStatusLabel(item.user_status, item.media_type, t)" />
      </div>
    </template>

    <template #overlay-left>
      <div class="absolute top-2 left-2">
        <CardMediaTypeBadge :media-type="item.media_type" />
      </div>
    </template>

    <template #poster-overlay>
      <div class="absolute inset-0 bg-gradient-to-t from-black/30 via-transparent to-transparent opacity-0 group-hover:opacity-100 transition-opacity duration-300"></div>
    </template>

    <template #actions>
      <MediaCardActions :visible="auth.isAuthenticated">
        <CardActionWatchlistToggle
          v-if="!item.user_status || item.user_status === 'planning'"
          :active="item.user_status === 'planning'"
          :loading="busy"
          :aria-label="planLabel"
          @trigger="togglePlanning"
        />
        <button
          v-if="item.user_status !== 'completed'"
          type="button"
          class="pointer-events-auto w-10 h-10 rounded-full flex items-center justify-center border shadow-lg transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 bg-emerald-700/90 border-emerald-600 text-white hover:bg-emerald-600"
          data-testid="complete"
          :disabled="busy"
          :title="completeLabel"
          :aria-label="completeLabel"
          @click.stop.prevent="save('completed')"
        >
          <Check class="w-4 h-4" :stroke-width="2.5" />
        </button>
        <CardActionRemoveHistoryEntry
          v-if="item.user_status && item.user_status !== 'planning'"
          :loading="busy"
          :aria-label="t('anime_manga_remove')"
          @trigger="confirmDialog?.showModal()"
        />
      </MediaCardActions>
    </template>

    <template #meta>
      <div class="mt-0.5 flex items-center gap-2 px-0.5">
        <p class="truncate text-xs text-muted" :title="subtitle">{{ subtitle }}</p>
        <CardProviderRating v-if="item.mean_score" :value="item.mean_score / 10" size="xs" />
      </div>
    </template>
  </MediaCardShell>

  <ConfirmDialog
    v-if="item.user_status && item.user_status !== 'planning'"
    ref="confirmDialog"
    :title="t('anime_manga_remove_title')"
    :message="t('anime_manga_remove_message')"
    :confirm-label="t('anime_manga_remove')"
    :loading="busy"
    @confirm="save(null)"
  />
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { Check } from '@lucide/vue'
import { trackingAPI } from '@/api'
import MediaCardActions from '@/components/cards/MediaCardActions.vue'
import MediaCardShell from '@/components/cards/MediaCardShell.vue'
import CardActionRemoveHistoryEntry from '@/components/cards/primitives/CardActionRemoveHistoryEntry.vue'
import CardActionWatchlistToggle from '@/components/cards/primitives/CardActionWatchlistToggle.vue'
import CardMediaTypeBadge from '@/components/cards/primitives/CardMediaTypeBadge.vue'
import CardProviderRating from '@/components/cards/primitives/CardProviderRating.vue'
import CardStatusBadge from '@/components/cards/primitives/CardStatusBadge.vue'
import CardUserRating from '@/components/cards/primitives/CardUserRating.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { useI18n } from '@/i18n'
import { useAuthStore } from '@/stores/auth'
import { ANIME_MANGA_BADGE_STATUSES, anilistDetails, anilistLink, anilistRelationLabel, animeMangaStatusLabel } from '@/utils/animeManga'
import { getApiErrorMessage } from '@/utils/errors'
import type { AniListCard, AniListSearchResult, AnimeMangaStatus } from '@/types/api'

const props = defineProps<{ item: AniListCard & Partial<Pick<AniListSearchResult, 'count'>>; relationType?: string }>()
const emit = defineEmits<{ error: [message: string] }>()

const auth = useAuthStore()
const { t } = useI18n()
const busy = ref(false)
const confirmDialog = ref<InstanceType<typeof ConfirmDialog> | null>(null)

// The score has its own pill, so it is left out of the text line.
const subtitle = computed(() => [
  props.relationType ? anilistRelationLabel(props.relationType, t) : '',
  anilistDetails({ ...props.item, mean_score: null }, t),
].filter(Boolean).join(' · '))

const statusLabel = (status: AnimeMangaStatus) => animeMangaStatusLabel(status, props.item.media_type, t)
const planLabel = computed(() => (props.item.user_status === 'planning'
  ? t('anime_manga_remove')
  : t('anime_manga_add_as', { status: statusLabel('planning') })))
const completeLabel = computed(() => t('anime_manga_mark_as', { status: statusLabel('completed') }))

async function save(status: AnimeMangaStatus | null) {
  if (busy.value) return
  busy.value = true
  const item = props.item
  try {
    const entry = status ? await trackingAPI.setAnimeMangaStatus(item.anilist_id, status) : null
    if (!entry) await trackingAPI.removeAnimeManga(item.anilist_id)
    confirmDialog.value?.close()
    // Updated in place, like movie cards, so the parent list keeps the new state.
    Object.assign(item, { user_status: entry?.status ?? null, user_score: entry?.score ?? null })
  } catch (error) {
    confirmDialog.value?.close()
    emit('error', getApiErrorMessage(error, t('anime_manga_save_failed')))
  } finally {
    busy.value = false
  }
}

function togglePlanning() {
  void save(props.item.user_status === 'planning' ? null : 'planning')
}
</script>
