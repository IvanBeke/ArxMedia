<template>
  <div>
    <DefineOptions>
      <button
        v-for="option in ANIME_MANGA_STATUSES"
        :key="option"
        type="button"
        class="control-option"
        :aria-pressed="option === status"
        :disabled="busy"
        @click="setStatus(option)"
      >
        <span>{{ animeMangaStatusLabel(option, mediaType, t) }}</span>
        <Check v-if="option === status" class="w-3.5 h-3.5 text-brand-400" aria-hidden="true" />
      </button>
      <div v-if="status" class="border-t border-surface-200 mt-1 pt-1">
        <button type="button" class="control-option remove-option" :disabled="busy" @click="askRemove">
          {{ t('anime_manga_remove') }}
        </button>
      </div>
    </DefineOptions>

    <details v-if="compact" ref="menuRef" class="control-menu">
      <summary class="row-pill-trigger">
        <span>{{ t('media_row_manage') }}</span>
        <ChevronDown class="w-3.5 h-3.5" aria-hidden="true" />
      </summary>
      <div class="control-panel right-0 w-52 p-1.5 menu-panel">
        <ReuseOptions />
      </div>
    </details>
    <WatchSplitButton
      v-else
      ref="splitRef"
      :label="buttonLabel"
      :active="Boolean(status) && status !== 'dropped'"
      :variant="status === 'dropped' ? 'danger' : 'default'"
      :menu-label="t('anime_manga_status_options')"
      :loading="busy"
      @trigger="onTrigger"
    >
      <template #menu>
        <ReuseOptions />
      </template>
    </WatchSplitButton>

    <ConfirmDialog
      ref="confirmDialog"
      :title="t('anime_manga_remove_title')"
      :message="t('anime_manga_remove_message')"
      :confirm-label="t('anime_manga_remove')"
      :loading="busy"
      @confirm="remove"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { createReusableTemplate, onClickOutside } from '@vueuse/core'
import { Check, ChevronDown } from '@lucide/vue'
import { trackingAPI } from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import WatchSplitButton from '@/components/WatchSplitButton.vue'
import { useI18n } from '@/i18n'
import { ANIME_MANGA_STATUSES, animeMangaStatusLabel } from '@/utils/animeManga'
import { getApiErrorMessage } from '@/utils/errors'
import type { AniListMediaType, AnimeMangaEntry, AnimeMangaStatus } from '@/types/api'

const props = withDefaults(defineProps<{
  anilistId: number
  mediaType: AniListMediaType
  status: AnimeMangaStatus | null
  compact?: boolean
}>(), { compact: false })
const emit = defineEmits<{ changed: [entry: AnimeMangaEntry | null]; error: [message: string] }>()

const [DefineOptions, ReuseOptions] = createReusableTemplate()
const { t } = useI18n()
const busy = ref(false)
const menuRef = ref<HTMLDetailsElement | null>(null)
const splitRef = ref<InstanceType<typeof WatchSplitButton> | null>(null)
const confirmDialog = ref<InstanceType<typeof ConfirmDialog> | null>(null)

const buttonLabel = computed(() => (props.status
  ? animeMangaStatusLabel(props.status, props.mediaType, t)
  : t(props.mediaType === 'anime' ? 'anime_add' : 'manga_add')))

const closeRowMenu = () => menuRef.value?.removeAttribute('open')
onClickOutside(menuRef, closeRowMenu)

async function save(action: () => Promise<AnimeMangaEntry | null>) {
  if (busy.value) return
  busy.value = true
  try {
    emit('changed', await action())
  } catch (error) {
    emit('error', getApiErrorMessage(error, t('anime_manga_save_failed')))
  } finally {
    busy.value = false
  }
}

function closeMenus() {
  closeRowMenu()
  splitRef.value?.closeMenu()
}

function setStatus(status: AnimeMangaStatus) {
  closeMenus()
  if (status === props.status) return
  void save(() => trackingAPI.setAnimeMangaStatus(props.anilistId, status))
}

function onTrigger() {
  if (props.status) splitRef.value?.toggleMenu()
  else void save(() => trackingAPI.setAnimeMangaStatus(props.anilistId, 'planning'))
}

function askRemove() {
  closeMenus()
  confirmDialog.value?.showModal()
}

async function remove() {
  await save(async () => {
    await trackingAPI.removeAnimeManga(props.anilistId)
    return null
  })
  confirmDialog.value?.close()
}
</script>

<style scoped src="../assets/menuControls.css"></style>
<style scoped src="../assets/rowControls.css"></style>

<style scoped>
.remove-option,
.remove-option:hover {
  color: var(--action-danger);
}
</style>
