<template>
  <div>
    <p v-if="resultText" role="status" class="mb-2 text-sm" :class="result?.kind === 'error' ? 'text-red-400' : 'text-emerald-400'">{{ resultText }}</p>
    <p v-if="connection" class="mb-2 text-xs font-semibold uppercase tracking-wide" :class="stateClass">{{ stateText }}</p>
    <p class="mb-3 text-xs text-muted">{{ text('api_import_description') }}</p>

    <p v-if="loading" class="text-sm text-muted">{{ t('api_import_loading') }}</p>
    <p v-else-if="!status" role="alert" class="text-xs text-red-400">{{ text('api_import_error_load') }}</p>
    <p v-else-if="!status.configured" class="text-xs text-amber-400">{{ text('api_import_not_configured') }}</p>
    <div v-else-if="connection?.pending" class="space-y-2">
      <p class="text-xs text-secondary">{{ text('api_import_finish_hint') }}</p>
      <div class="flex flex-wrap gap-2">
        <button type="button" class="btn-primary text-sm" :disabled="busy" @click="modalOpen = true">{{ t('api_import_finish') }}</button>
        <button type="button" class="btn-ghost text-sm" :disabled="busy" @click="cancelSetup">{{ t('common_cancel') }}</button>
      </div>
    </div>
    <div v-else-if="connection" class="space-y-2">
      <p class="text-xs text-secondary">
        {{ t('api_import_next_run') }}: {{ nextRun ? formatDateTimeByLocale(nextRun) : '—' }}
        · {{ t('api_import_last_run') }}: {{ connection.last_run ? formatDateTimeByLocale(connection.last_run.at) : '—' }}
      </p>
      <p v-if="connection.needs_reconnect" role="alert" class="text-xs text-amber-400">{{ text('api_import_reconnect') }}</p>
      <p v-if="connection.last_run?.error" class="text-xs text-red-400">{{ connection.last_run.error }}</p>
      <div class="flex flex-wrap items-center gap-2">
        <button v-if="connection.needs_reconnect" type="button" class="btn-primary text-sm" :disabled="busy" @click="connect">{{ text('api_import_connect') }}</button>
        <button v-else type="button" class="btn-primary text-sm" :disabled="busy" @click="openModal('sync')">{{ t('api_import_sync_now') }}</button>
        <button type="button" class="btn-ghost px-2 border-red-500/40 text-red-300 hover:bg-red-500/10" :disabled="busy" :title="t('api_import_disconnect')" :aria-label="t('api_import_disconnect')" @click="disconnectDialog?.showModal()">
          <Unplug class="h-4 w-4" aria-hidden="true" />
        </button>
        <button v-if="!connection.needs_reconnect" type="button" class="btn-ghost px-2" :disabled="busy" :title="t('api_import_settings')" :aria-label="t('api_import_settings')" @click="openModal('settings')">
          <Settings class="h-4 w-4" aria-hidden="true" />
        </button>
        <div v-if="provider === 'wetrakr'" class="flex items-center gap-1">
          <label class="cursor-pointer">
            <input type="checkbox" role="switch" class="peer sr-only" :checked="connection.two_way_sync" :disabled="busy" @change="toggleTwoWaySync" />
            <span class="relative flex h-8 items-center whitespace-nowrap rounded-full bg-surface-300 pl-8 pr-3 text-xs font-medium text-primary transition-all after:absolute after:left-1 after:top-1 after:h-6 after:w-6 after:rounded-full after:bg-white after:transition-all peer-checked:bg-brand-500 peer-checked:pl-3 peer-checked:pr-8 peer-checked:text-white peer-checked:after:left-[calc(100%-1.75rem)] peer-focus-visible:ring-2 peer-focus-visible:ring-brand-400 peer-disabled:opacity-50">{{ t('wetrakr_two_way_sync') }}</span>
          </label>
          <button type="button" class="text-muted hover:text-primary" :popovertarget="syncInfoId" :aria-label="t('wetrakr_sync_info_label')">
            <Info class="h-4 w-4" aria-hidden="true" />
          </button>
          <div :id="syncInfoId" popover class="m-auto w-full max-w-md rounded-xl border border-surface-200 bg-surface-100 p-5 text-sm text-secondary shadow-xl backdrop:bg-black/60">
            <p class="font-semibold text-primary">{{ t('wetrakr_imports_only') }}</p>
            <p class="mt-1">{{ t('wetrakr_imports_only_description') }}</p>
            <p class="mt-4 font-semibold text-primary">{{ t('wetrakr_two_way_sync') }}</p>
            <p class="mt-1">{{ t('wetrakr_two_way_sync_description') }}</p>
            <p class="mt-2">{{ t('wetrakr_failed_hint') }}</p>
            <p class="mt-2">{{ t('wetrakr_two_way_off_note') }}</p>
          </div>
        </div>
      </div>
    </div>
    <button v-else type="button" class="btn-primary w-full text-sm" :disabled="busy" @click="connect">{{ text('api_import_connect') }}</button>

    <div class="mt-3 space-y-1 text-xs text-muted">
      <p v-if="provider === 'anilist' && connection?.access_expires_at">{{ t('anilist_import_expires', { date: formatDateByLocale(connection.access_expires_at) }) }}</p>
      <a :href="revokeUrl" target="_blank" rel="noopener noreferrer" class="text-brand-400 hover:text-brand-300">{{ text('api_import_revoke') }}</a>
    </div>

    <p v-if="notice" role="status" class="mt-2 text-xs text-emerald-400">{{ notice }}</p>
    <p v-if="error && !modalOpen" role="alert" class="mt-2 text-xs text-red-400">{{ error }}</p>

    <ApiImportModal
      :open="modalOpen"
      :variant="variant"
      :title="modalText.title"
      :hint="modalText.hint"
      :confirm-label="modalText.confirm"
      :cancel-label="modalText.cancel"
      :busy="busy"
      :error="modalOpen ? error : ''"
      :initial="initialForm"
      @confirm="confirmModal"
      @cancel="closeModal"
    />
    <ConfirmDialog
      ref="disconnectDialog"
      :title="text('api_import_disconnect_title')"
      :message="t(provider === 'wetrakr' ? 'wetrakr_disconnect_message' : 'anilist_disconnect_message')"
      :confirm-label="t('api_import_disconnect')"
      :loading="busy"
      @confirm="confirmDisconnect"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, useId, watch } from 'vue'
import { Info, Settings, Unplug } from '@lucide/vue'
import { trackingAPI } from '@/api'
import ApiImportModal from '@/components/ApiImportModal.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { DATA_IMPORT_MODE } from '@/constants/tracking'
import { formatDateByLocale, formatDateTimeByLocale, useI18n, type MessageKey } from '@/i18n'
import { getApiErrorMessage } from '@/utils/errors'
import { instantEpochMs } from '@/utils/temporal'
import type { ApiImportForm, ApiImportModalVariant, ApiImportProvider, ApiImportResult, ApiImportStatus, DataTransferJob, ScheduledImport } from '@/types/api'

/** `finishedJobs` changes when an import ends, so the last run and its error are read again. */
const props = defineProps<{ provider: ApiImportProvider; finishedJobs?: number }>()
const emit = defineEmits<{ (e: 'active'): void; (e: 'logCleared'): void; (e: 'started', job: DataTransferJob): void }>()
const { t } = useI18n()
const syncInfoId = useId()

const providerName = props.provider === 'anilist' ? 'AniList' : 'WeTrakr'
const revokeUrl = props.provider === 'anilist'
  ? 'https://anilist.co/settings/apps'
  : 'https://wetrakr.com/profile/settings/connectedapps'
const endpoints = props.provider === 'anilist'
  ? {
      status: trackingAPI.getAniListStatus,
      authorize: trackingAPI.authorizeAniList,
      confirm: trackingAPI.confirmAniList,
      sync: trackingAPI.syncAniList,
      updateSettings: trackingAPI.updateAniListSettings,
      disconnect: trackingAPI.disconnectAniList,
    }
  : {
      status: trackingAPI.getWetrakrStatus,
      authorize: trackingAPI.authorizeWetrakr,
      confirm: trackingAPI.confirmWetrakr,
      sync: trackingAPI.syncWetrakr,
      updateSettings: trackingAPI.updateWetrakrSettings,
      disconnect: trackingAPI.disconnectWetrakr,
    }
const text = (key: MessageKey) => t(key, { provider: providerName })

const status = ref<ApiImportStatus | null>(null)
const loading = ref(true)
const result = ref<ApiImportResult | null>(null)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const modalOpen = ref(false)
const requestedModal = ref<'settings' | 'sync'>('settings')

const connection = computed(() => status.value?.connection ?? null)
const variant = computed<ApiImportModalVariant>(() => (connection.value?.pending ? 'setup' : requestedModal.value))

const resultReasonKeys: Record<string, MessageKey> = {
  not_configured: 'api_import_not_configured',
  denied: 'api_import_result_denied',
  invalid_state: 'api_import_result_invalid_state',
  exchange_failed: 'api_import_result_exchange_failed',
}
const resultText = computed(() => {
  if (result.value?.kind === 'connected') return text('api_import_result_connected')
  if (result.value?.kind !== 'error') return ''
  const reasonKey = resultReasonKeys[result.value.reason]
  return text('api_import_result_error') + (reasonKey ? ` ${text(reasonKey)}` : '')
})

const modalText = computed(() => {
  if (variant.value === 'setup') {
    return { title: text('api_import_modal_title'), hint: t('api_import_modal_hint'), confirm: t('api_import_modal_confirm'), cancel: t('api_import_modal_cancel') }
  }
  if (variant.value === 'sync') {
    return { title: t('api_import_sync_now'), hint: text('api_import_sync_hint'), confirm: t('api_import_modal_confirm'), cancel: t('common_cancel') }
  }
  return { title: t('api_import_settings'), hint: t('api_import_settings_hint'), confirm: t('common_save'), cancel: t('common_cancel') }
})
const initialForm = computed<ApiImportForm>(() => {
  if (variant.value === 'settings') return { frequency: 'daily', schedules: toSchedules(connection.value?.schedules ?? []) }
  return { frequency: 'once', schedules: [{ run_at: '03:00', import_mode: DATA_IMPORT_MODE.UPDATE_EXISTING }] }
})
const nextRun = computed(() => {
  if (connection.value?.needs_reconnect) return null
  const upcoming = (connection.value?.schedules ?? []).flatMap((schedule) => schedule.next_run_at ?? [])
  return upcoming.sort((a, b) => instantEpochMs(a) - instantEpochMs(b))[0] ?? null
})
const stateText = computed(() => {
  if (connection.value?.pending) return t('api_import_pending')
  if (connection.value?.needs_reconnect) return t('api_import_needs_reconnect')
  return t('api_import_active')
})
const stateClass = computed(() => {
  if (connection.value?.needs_reconnect || connection.value?.pending) return 'text-amber-400'
  return 'text-emerald-400'
})

watch(() => props.finishedJobs, () => void loadStatus(false))

watch(() => connection.value?.pending, (pending) => {
  if (pending) modalOpen.value = true
})

function toSchedules(schedules: ScheduledImport[]): ScheduledImport[] {
  return schedules.map(({ id, run_at, import_mode }) => ({ id, run_at, import_mode }))
}

/** `announce` is off for reloads, so they do not switch the tab the user is on. */
async function loadStatus(announce = true) {
  try {
    status.value = await endpoints.status()
    if (announce && status.value.connection) emit('active')
  } catch {
    status.value = null
  } finally {
    loading.value = false
  }
}

/** Reads the outcome the provider's redirect left in the URL, then removes it. */
function readRedirectResult() {
  const url = new URL(window.location.href)
  const kind = url.searchParams.get(props.provider)
  if (kind !== 'configure' && kind !== 'connected' && kind !== 'error') return
  result.value = { kind, reason: url.searchParams.get('reason') || '' }
  url.searchParams.delete(props.provider)
  url.searchParams.delete('reason')
  window.history.replaceState(window.history.state, '', url.pathname + url.search + url.hash)
  emit('active')
}

async function run(action: () => Promise<void>, fallback: MessageKey): Promise<boolean> {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await action()
    return true
  } catch (e) {
    error.value = getApiErrorMessage(e, text(fallback))
    return false
  } finally {
    busy.value = false
    void loadStatus()
  }
}

const startImport = (request: () => Promise<DataTransferJob>) => run(async () => {
  const job = await request()
  notice.value = t('api_import_notice_started')
  emit('started', job)
}, 'api_import_error_confirm')

function saveSchedules(schedules: ScheduledImport[]) {
  const unchanged = JSON.stringify(toSchedules(schedules)) === JSON.stringify(toSchedules(connection.value?.schedules ?? []))
  if (unchanged) return Promise.resolve(true)
  return run(async () => {
    await endpoints.updateSettings({ schedules })
  }, 'api_import_error_save')
}

async function toggleTwoWaySync(event: Event) {
  const input = event.target as HTMLInputElement
  error.value = ''
  notice.value = ''
  // Not through `run`: its busy state would disable every button for a moment.
  try {
    const saved = await trackingAPI.setWetrakrTwoWaySync(input.checked)
    if (status.value) status.value.connection = saved
    // Turning it off empties the log on the server.
    if (!saved.two_way_sync) emit('logCleared')
  } catch (e) {
    input.checked = !input.checked
    error.value = getApiErrorMessage(e, text('api_import_error_save'))
  }
}

const disconnect = () => run(async () => {
  await endpoints.disconnect()
  emit('logCleared')
}, 'api_import_error_disconnect')

const disconnectDialog = ref<InstanceType<typeof ConfirmDialog> | null>(null)

async function confirmDisconnect() {
  await disconnect()
  disconnectDialog.value?.close()
}

const cancelSetup = async () => {
  if (await disconnect()) modalOpen.value = false
}

const connect = () => run(async () => {
  const { authorize_url } = await endpoints.authorize()
  window.location.assign(authorize_url)
}, 'api_import_error_connect')

function openModal(kind: 'settings' | 'sync') {
  requestedModal.value = kind
  error.value = ''
  modalOpen.value = true
}

function submit({ frequency, schedules }: ApiImportForm) {
  if (variant.value === 'settings') return saveSchedules(schedules)
  const [{ run_at, import_mode }] = schedules as [ScheduledImport]
  if (variant.value === 'sync') return startImport(() => endpoints.sync(import_mode))
  return startImport(() => endpoints.confirm({ frequency, run_at, import_mode }))
}

async function confirmModal(form: ApiImportForm) {
  if (await submit(form)) modalOpen.value = false
}

function closeModal() {
  if (variant.value === 'setup') void cancelSetup()
  else modalOpen.value = false
}

onMounted(() => {
  readRedirectResult()
  void loadStatus()
})
</script>
