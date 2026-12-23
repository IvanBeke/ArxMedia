<template>
  <div class="flex flex-col">
    <MediaCardShell
      :poster-url="card.posterUrl"
      :poster-alt="card.posterAlt"
      :poster-link-to="resolvedPosterLinkTo"
      :poster-aria-label="t('card_open_title', { title: card.title })"
      :title-link-to="resolvedTitleLinkTo"
      :title-text="card.title"
      :title-tooltip="card.titleTooltip"
      :subtitle-link-to="resolvedTitleLinkTo"
      :subtitle-text="showMeta ? card.subtitle : ''"
      :subtitle-tooltip="card.subtitleTooltip"
      poster-hover-effect="dim"
      poster-frame-class="rounded-lg"
    >
      <template #overlay-right>
        <div class="absolute top-2 right-2 z-10 flex flex-col items-end gap-1">
          <CardEpisodeCodePill
            v-if="card.episodeCode.visible"
            :season-number="card.episodeCode.seasonNumber"
            :episode-number="card.episodeCode.episodeNumber"
            variant="pill"
            size="s"
            extra-class="shadow ring-1 ring-black/10"
          />
          <EpisodeTypePill
            v-if="card.episodeCode.visible"
            :value="entry.episode_type"
            class="shadow ring-1 ring-black/10"
          />
          <CardUserRating v-if="hasRating" :value="card.userRating!" size="xs" />
        </div>
      </template>

      <template #overlay-left>
        <div v-if="card.showMediaTypeBadge || $slots['poster-badge']" class="absolute top-2 left-2 z-10 flex flex-col items-start gap-1">
          <CardMediaTypeBadge v-if="card.showMediaTypeBadge" :media-type="card.mediaType" />
          <slot v-if="$slots['poster-badge']" name="poster-badge" />
        </div>
      </template>

      <template #title>
        <slot name="title" :display-title="card.title" :title-link-to="resolvedTitleLinkTo" :entry="entry">
          <RouterLink :to="resolvedTitleLinkTo" class="block px-2 pt-2 pb-1" :title="card.titleTooltip">
            <p class="text-sm text-primary font-medium leading-snug break-words hover:text-brand-400">{{ card.title }}</p>
          </RouterLink>
        </slot>
      </template>

      <template #subtitle>
        <div class="px-2">
          <slot name="meta" :subtitle="card.subtitle" :timestamp-label="timestampLabel" :entry="entry">
            <p v-if="showMeta && card.subtitle" class="text-xs text-muted leading-snug break-words" :title="card.subtitleTooltip">{{ card.subtitle }}</p>
          </slot>
        </div>
      </template>

      <template #footer>
        <div class="px-2 pb-2 space-y-0.5">
          <slot name="timestamp" :timestamp-label="timestampLabel" :entry="entry">
            <p v-if="showTimestamp && timestampLabel" class="text-xs text-muted">{{ timestampLabel }}</p>
          </slot>
        </div>
      </template>

      <template #actions>
        <MediaCardActions :visible="showRemoveAction">
          <CardActionRemoveHistoryEntry
            :loading="removeLoading"
            @trigger="removeDialog?.showModal()"
          />
        </MediaCardActions>
      </template>
    </MediaCardShell>

    <ConfirmDialog
      v-if="showRemoveAction"
      ref="removeDialog"
      :title="t('card_remove_history_entry')"
      :message="removeConfirmText"
      :confirm-label="t('arr_remove_action')"
      :cancel-label="t('card_remove_history_keep')"
      @confirm="confirmRemove"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import MediaCardActions from '@/components/cards/MediaCardActions.vue'
import MediaCardShell from '@/components/cards/MediaCardShell.vue'
import CardActionRemoveHistoryEntry from '@/components/cards/primitives/CardActionRemoveHistoryEntry.vue'
import CardEpisodeCodePill from '@/components/cards/primitives/CardEpisodeCodePill.vue'
import CardMediaTypeBadge from '@/components/cards/primitives/CardMediaTypeBadge.vue'
import CardUserRating from '@/components/cards/primitives/CardUserRating.vue'
import EpisodeTypePill from '@/components/EpisodeTypePill.vue'
import { useMediaCardModel } from '@/composables/useMediaCardModel'
import { useI18n } from '@/i18n'
import { formatIsoAsDDMMYYYY, formatIsoTimeHHMM } from '@/utils/temporal'
import type { WatchEntry } from '@/types/api'

const props = withDefaults(defineProps<{
  entry: WatchEntry
  linkTo: string
  posterLinkTo?: string
  titleLinkTo?: string
  timestamp?: string
  timestampText?: string
  showMeta?: boolean
  showTimestamp?: boolean
  showRemoveAction?: boolean
  removeLoading?: boolean
  removeConfirmText?: string
}>(), {
  posterLinkTo: '', titleLinkTo: '', timestamp: '', timestampText: '', showMeta: true,
  showTimestamp: true, showRemoveAction: false, removeLoading: false, removeConfirmText: '',
})

const emit = defineEmits<{ 'action:history-remove': [entry: WatchEntry] }>()

const removeDialog = ref<InstanceType<typeof ConfirmDialog> | null>(null)

function confirmRemove() {
  removeDialog.value?.close()
  emit('action:history-remove', props.entry)
}

const resolvedPosterLinkTo = computed(() => props.posterLinkTo || props.linkTo)
const resolvedTitleLinkTo = computed(() => props.titleLinkTo || props.linkTo)

const { model } = useMediaCardModel(
  'history',
  computed(() => props.entry),
  computed(() => ({
    posterLinkTo: resolvedPosterLinkTo.value,
    titleLinkTo: resolvedTitleLinkTo.value,
    subtitleLinkTo: resolvedTitleLinkTo.value,
    showMediaTypeBadge: true,
  }))
)

const card = computed(() => model.value)
const { t } = useI18n()
const hasRating = computed(() => card.value.userRating !== null && card.value.userRating !== undefined)

const timestampLabel = computed(() => {
  if (props.timestampText) {
    return props.timestampText
  }
  const rawTimestamp = props.timestamp || props.entry.watched_at
  if (!rawTimestamp) return t('watch_date_unknown')
  const datePart = formatIsoAsDDMMYYYY(rawTimestamp)
  const timePart = formatIsoTimeHHMM(rawTimestamp)
  if (!datePart || !timePart) return ''
  return `${datePart} · ${timePart}`
})
</script>
