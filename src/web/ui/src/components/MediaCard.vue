<template>
  <WatchedDateTimePicker
    :open="showDatePicker"
    :initial-value="pickerInitialValue"
    :title="t('card_when_watched')"
    @confirm="handleDatePickerConfirm"
    @cancel="handleDatePickerCancel"
  />

  <MediaCardShell
    :poster-url="posterUrl"
    :poster-alt="title"
    :poster-link-to="linkTo"
    :poster-aria-label="t('card_open_title', { title })"
    :title-link-to="linkTo"
    :title-text="title"
  >
    <template #overlay-right>
      <div v-if="card.status.visible || card.hasUserRating" class="absolute top-2 right-2 flex items-center gap-1.5">
        <CardUserRating v-if="card.userRating !== null && card.userRating !== undefined" :value="card.userRating" size="xs" />
        <CardStatusBadge v-if="card.status.visible" :status="card.status.value" />
      </div>
    </template>

    <template #overlay-left>
      <div v-if="card.showMediaTypeBadge" class="absolute top-2 left-2">
        <CardMediaTypeBadge :media-type="card.mediaType" />
      </div>
    </template>

    <template #poster-overlay>
      <div class="absolute inset-0 bg-gradient-to-t from-black/30 via-transparent to-transparent opacity-0 group-hover:opacity-100 transition-opacity duration-300"></div>
    </template>

    <template #actions>
      <MediaCardActions :visible="showAnyAction">
        <CardActionWatchlistToggle
          v-if="showWatchlistAction"
          :active="isInWatchlist"
          :loading="isLoading(resolvedMediaType, actionId)"
          :pulsing="isPulsing(resolvedMediaType, actionId)"
          :aria-label="watchlistAriaLabel"
          @trigger="onWatchlistTrigger"
        />
        <CardActionRemoveHistoryEntry
          v-if="showRemoveWatchedQuickActionButton"
          :loading="isWatchedLoading(resolvedMediaType, actionId)"
          :aria-label="removeWatchedAriaLabel"
          @trigger="openRemoveHistoryDialog"
        />
        <CardActionWatchedMenu
          v-if="showWatchedQuickActionButton"
          :release-date="card.actions.watchedMenu.releaseDate"
          :loading="isWatchedLoading(resolvedMediaType, actionId)"
          :pulsing="isWatchedPulsing(resolvedMediaType, actionId)"
          :aria-label="watchedAriaLabel"
          @select="selectWatchOption"
        />
        <CardActionRemoveHistoryEntry
          v-if="showListRemoveActionButton"
          :loading="removingFromList"
          :aria-label="t('card_remove_from_list')"
          @trigger="openRemoveFromListDialog"
        />
        <CardActionWatchlistToggle
          v-if="showListAddActionButton"
          :active="false"
          :loading="addingToList"
          :pulsing="false"
          :aria-label="t('media_row_add_to_list')"
          @trigger="addToListAction"
        />
      </MediaCardActions>
    </template>

    <template #meta>
      <div class="mt-0.5 flex items-center gap-2 px-0.5">
        <p class="text-xs text-gray-500">
          <span>{{ card.releaseDate }}</span>
        </p>
        <CardProviderRating v-if="card.providerRating" :value="card.providerRating" size="xs" />
      </div>
    </template>
  </MediaCardShell>

  <ConfirmDialog
    ref="removeHistoryDialog"
    :title="t('card_remove_history_title')"
    :message="removeHistoryConfirmText"
    :confirm-label="t('arr_remove_action')"
    :cancel-label="t('card_remove_history_keep')"
    @confirm="confirmRemoveHistory"
  />

  <ConfirmDialog
    v-if="confirmWatchlistRemoval"
    ref="removeFromWatchlistDialog"
    :title="t('card_remove_watchlist_title')"
    :message="t('card_remove_watchlist_message')"
    :confirm-label="t('arr_remove_action')"
    :cancel-label="t('card_remove_watchlist_keep')"
    @confirm="confirmRemoveFromWatchlist"
  />

  <ConfirmDialog
    ref="removeFromListDialog"
    :title="t('card_remove_from_list_title')"
    :message="t('card_remove_from_list_message')"
    :confirm-label="t('arr_remove_action')"
    :cancel-label="t('card_remove_from_list_keep')"
    :loading-label="t('arr_removing')"
    :loading="removingFromList"
    @confirm="confirmRemoveFromList"
  />
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { trackingAPI } from '@/api'
import MediaCardShell from '@/components/cards/MediaCardShell.vue'
import MediaCardActions from '@/components/cards/MediaCardActions.vue'
import CardActionWatchlistToggle from '@/components/cards/primitives/CardActionWatchlistToggle.vue'
import CardActionRemoveHistoryEntry from '@/components/cards/primitives/CardActionRemoveHistoryEntry.vue'
import CardActionWatchedMenu from '@/components/cards/primitives/CardActionWatchedMenu.vue'
import CardMediaTypeBadge from '@/components/cards/primitives/CardMediaTypeBadge.vue'
import CardProviderRating from '@/components/cards/primitives/CardProviderRating.vue'
import CardStatusBadge from '@/components/cards/primitives/CardStatusBadge.vue'
import CardUserRating from '@/components/cards/primitives/CardUserRating.vue'
import { MEDIA_TYPE, WATCH_ENTRY_STATUS } from '@/constants/tracking'
import { useMediaCardModel } from '@/composables/useMediaCardModel'
import { useMediaCardQuickActions } from '@/composables/useMediaCardQuickActions'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { useAuthStore } from '@/stores/auth'
import WatchedDateTimePicker from '@/components/WatchedDateTimePicker.vue'
import { useI18n } from '@/i18n'
import { getApiErrorMessage } from '@/utils/errors'
import type { MediaCardItem } from '@/composables/useMediaCardModel'
import type { MediaType } from '@/types/api'
import type { WatchEntryStatus } from '@/types/tracking'
import type { MediaStatusChangedPayload } from '@/utils/mediaStatusSync'
import type { WatchedAtOption } from '@/utils/watchOptions'

const props = withDefaults(defineProps<{
  item: MediaCardItem & { media_type?: MediaType }
  mediaType?: MediaType
  hideWatchlistAction?: boolean
  hideWatchedAction?: boolean
  allowWatchedRemoval?: boolean
  confirmWatchlistRemoval?: boolean
  showListRemoveAction?: boolean
  showListAddAction?: boolean
  listContextId?: number | string | null
  watched?: boolean
  status?: WatchEntryStatus
  removeWatchedQuickActionConfirmText?: string
}>(), {
  mediaType: MEDIA_TYPE.MOVIE, hideWatchlistAction: false, hideWatchedAction: false,
  allowWatchedRemoval: true, confirmWatchlistRemoval: false, showListRemoveAction: false, showListAddAction: false,
  listContextId: null, watched: false, status: WATCH_ENTRY_STATUS.NONE,
  removeWatchedQuickActionConfirmText: '',
})

const emit = defineEmits<{
  error: [message: string]
  'status-changed': [payload: MediaStatusChangedPayload]
  'watchlist-removed': [payload: { tmdb_id: number | undefined; media_type: MediaType }]
  'list-item-removed': [payload: { list_id: number; item_id: number; tmdb_id: number | null; media_type: MediaType }]
  'list-item-added': [payload: { list_id: number; tmdb_id: number; media_type: MediaType }]
}>()
const auth = useAuthStore()
const { t } = useI18n()

function emitError(message: string) {
  emit('error', message)
}

const {
  showDatePicker,
  pickerInitialValue,
  handleDatePickerConfirm,
  handleDatePickerCancel,
  canToggleWatchlist,
  isWatchedStatus,
  getWatchlistAriaLabel,
  getActionId,
  isLoading,
  isPulsing,
  isWatchedLoading,
  isWatchedPulsing,
  handleQuickAction,
  handleWatchOption,
  handleRemoveWatched,
} = useMediaCardQuickActions({ onError: emitError })

const { model } = useMediaCardModel(
  'mixed',
  computed(() => props.item),
  computed(() => ({
    mediaType: props.mediaType,
    watched: props.watched || props.item?.user_status?.status === WATCH_ENTRY_STATUS.WATCHED || props.item?.user_status?.status === WATCH_ENTRY_STATUS.WATCHING,
    status: props.status !== WATCH_ENTRY_STATUS.NONE ? props.status : (props.item?.user_status?.status || WATCH_ENTRY_STATUS.NONE),
    showMediaTypeBadge: true,
    showQuickAction: false,
    showWatchedQuickAction: false,
  }))
)

const card = computed(() => model.value)
const title = computed(() => card.value.title)
const posterUrl = computed(() => card.value.posterUrl)
const linkTo = computed(() => card.value.titleLinkTo)
const resolvedMediaType = computed(() => props.mediaType || card.value.mediaType)
const actionId = computed(() => getActionId(props.item) ?? 0)
const isInWatchlist = computed(() => props.item?.user_status?.status === WATCH_ENTRY_STATUS.PLAN_TO_WATCH)
const interactiveEnabled = computed(() => auth.isAuthenticated)
const isWatchedOrWatching = computed(() => {
  return isWatchedStatus(props.item)
})
const showWatchlistAction = computed(() => {
  if (!interactiveEnabled.value || props.hideWatchlistAction) {
    return false
  }
  return canToggleWatchlist(props.item)
})
const showWatchedQuickActionButton = computed(() => {
  if (!interactiveEnabled.value || props.hideWatchedAction) {
    return false
  }
  return !isWatchedOrWatching.value
})
const showRemoveWatchedQuickActionButton = computed(() => {
  if (!interactiveEnabled.value || props.hideWatchedAction || !props.allowWatchedRemoval) {
    return false
  }
  return isWatchedOrWatching.value
})
const showListRemoveActionButton = computed(() => {
  return interactiveEnabled.value && props.showListRemoveAction && Boolean(props.listContextId) && Boolean(props.item?.id)
})
const showListAddActionButton = computed(() => {
  return interactiveEnabled.value && props.showListAddAction && Boolean(props.listContextId) && Boolean(props.item?.tmdb_id || props.item?.id)
})
const showAnyAction = computed(() => {
  return showWatchlistAction.value
    || showWatchedQuickActionButton.value
    || showRemoveWatchedQuickActionButton.value
    || showListRemoveActionButton.value
    || showListAddActionButton.value
})
const watchlistAriaLabel = computed(() => getWatchlistAriaLabel(resolvedMediaType.value, isInWatchlist.value, props.item?.user_status?.status_changed_at ?? null))
const watchedAriaLabel = computed(() => t('tracking_mark_as_watched'))
const removeWatchedAriaLabel = computed(() => t('card_remove_watched_aria'))
const removeHistoryConfirmText = computed(() => {
  if (props.removeWatchedQuickActionConfirmText) {
    return props.removeWatchedQuickActionConfirmText
  }
  if (card.value.mediaType === MEDIA_TYPE.TV) {
    return t('card_remove_history_confirm_show')
  }
  return t('card_remove_history_confirm_movie')
})

const removeHistoryDialog = ref<InstanceType<typeof ConfirmDialog> | null>(null)
const removeFromListDialog = ref<InstanceType<typeof ConfirmDialog> | null>(null)
const removeFromWatchlistDialog = ref<InstanceType<typeof ConfirmDialog> | null>(null)
const removingFromList = ref(false)
const addingToList = ref(false)

function openRemoveHistoryDialog() {
  removeHistoryDialog.value?.showModal()
}

function confirmRemoveHistory() {
  removeWatchedAction()
}

function openRemoveFromListDialog() {
  removeFromListDialog.value?.showModal()
}

function emitStatusChanged() {
  const status = props.item.user_status
  emit('status-changed', {
    tmdb_id: props.item?.tmdb_id || props.item?.id,
    media_type: resolvedMediaType.value,
    status: status?.status || WATCH_ENTRY_STATUS.NONE,
    watched_at: status?.watched_at || null,
    status_changed_at: status?.status_changed_at || null,
  })
}

function onWatchlistTrigger() {
  if (props.confirmWatchlistRemoval && isInWatchlist.value) {
    removeFromWatchlistDialog.value?.showModal()
    return
  }
  toggleWatchlistAction()
}

function confirmRemoveFromWatchlist() {
  removeFromWatchlistDialog.value?.close()
  toggleWatchlistAction()
}

async function toggleWatchlistAction() {
  const result = await handleQuickAction(props.item, resolvedMediaType.value)
  if (!result) {
    return
  }
  emitStatusChanged()
  if (result === 'removed') {
    emit('watchlist-removed', {
      tmdb_id: props.item?.tmdb_id || props.item?.id,
      media_type: resolvedMediaType.value,
    })
  }
}

async function selectWatchOption(option: WatchedAtOption | string) {
  const nextStatus = await handleWatchOption(props.item, resolvedMediaType.value, option)
  if (!nextStatus) {
    return
  }
  emitStatusChanged()
}

async function removeWatchedAction() {
  const removed = await handleRemoveWatched(props.item, resolvedMediaType.value)
  if (!removed) {
    return
  }
  emitStatusChanged()
}

async function confirmRemoveFromList() {
  if (removingFromList.value || !props.listContextId || !props.item?.id) {
    return
  }
  removingFromList.value = true
  try {
    await trackingAPI.removeFromList(props.listContextId, props.item.id)
    removeFromListDialog.value?.close()
    emit('list-item-removed', {
      list_id: Number(props.listContextId),
      item_id: props.item.id,
      tmdb_id: props.item?.tmdb_id || null,
      media_type: resolvedMediaType.value,
    })
  } catch (error) {
    emitError(getApiErrorMessage(error, t('card_remove_from_list_failed')))
  } finally {
    removingFromList.value = false
  }
}

async function addToListAction() {
  if (addingToList.value || !props.listContextId) {
    return
  }
  const tmdbId = Number(props.item?.tmdb_id || props.item?.id)
  if (!tmdbId) {
    emitError(t('list_item_add_failed'))
    return
  }
  addingToList.value = true
  try {
    await trackingAPI.addToList(props.listContextId, {
      media_type: resolvedMediaType.value,
      tmdb_id: tmdbId,
    })
    emit('list-item-added', {
      list_id: Number(props.listContextId),
      tmdb_id: tmdbId,
      media_type: resolvedMediaType.value,
    })
  } catch (error) {
    emitError(getApiErrorMessage(error, t('list_item_add_failed')))
  } finally {
    addingToList.value = false
  }
}
</script>
