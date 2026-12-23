<template>
  <div>
    <p v-if="resultText" role="status" class="mb-2 text-sm" :class="result?.kind === 'error' ? 'text-red-400' : 'text-emerald-400'">{{ resultText }}</p>
    <p v-if="connection" class="mb-2 text-xs font-semibold uppercase tracking-wide" :class="stateClass">{{ stateText }}</p>
    <p class="mb-3 text-xs text-muted">{{ t('wetrakr_api_description') }}</p>

    <p v-if="loading" class="text-sm text-muted">{{ t('wetrakr_api_loading') }}</p>
    <p v-else-if="!status" role="alert" class="text-xs text-red-400">{{ t('wetrakr_api_error_load') }}</p>
    <p v-else-if="!status.configured" class="text-xs text-amber-400">{{ t('wetrakr_api_not_configured') }}</p>
    <div v-else-if="connection?.pending" class="space-y-2">
      <p class="text-xs text-secondary">{{ t('wetrakr_api_finish_hint') }}</p>
      <div class="flex flex-wrap gap-2">
        <button type="button" class="btn-primary text-sm" :disabled="busy" @click="modalOpen = true">{{ t('wetrakr_api_finish') }}</button>
        <button type="button" class="btn-ghost text-sm" :disabled="busy" @click="cancelSetup">{{ t('common_cancel') }}</button>
      </div>
    </div>
    <div v-else-if="connection" class="space-y-2">
      <p class="text-xs text-secondary">
        {{ t('wetrakr_api_next_run') }}: {{ nextRun ? formatDateTimeByLocale(nextRun) : '—' }}
        · {{ t('wetrakr_api_last_run') }}: {{ lastRun?.last_run_at ? formatDateTimeByLocale(lastRun.last_run_at) : '—' }}
      </p>
      <p v-if="connection.needs_reconnect" role="alert" class="text-xs text-amber-400">{{ t('wetrakr_api_reconnect') }}</p>
      <p v-if="lastRun?.last_error" class="text-xs text-red-400">{{ lastRun.last_error }}</p>
      <div class="flex flex-wrap gap-2">
        <button v-if="connection.needs_reconnect" type="button" class="btn-primary text-sm" :disabled="busy" @click="connect">{{ t('wetrakr_api_connect') }}</button>
        <template v-else>
          <button type="button" class="btn-ghost text-sm" :disabled="busy" @click="openModal('settings')">{{ t('wetrakr_api_settings') }}</button>
          <button type="button" class="btn-primary text-sm" :disabled="busy" @click="openModal('sync')">{{ t('wetrakr_api_sync_now') }}</button>
        </template>
        <button type="button" class="btn-ghost text-sm border-red-500/40 text-red-300 hover:bg-red-500/10" :disabled="busy" @click="disconnect">{{ t('wetrakr_api_disconnect') }}</button>
      </div>
    </div>
    <button v-else type="button" class="btn-primary w-full text-sm" :disabled="busy" @click="connect">{{ t('wetrakr_api_connect') }}</button>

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
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { trackingAPI } from '@/api'
import ApiImportModal from '@/components/ApiImportModal.vue'
import { DATA_IMPORT_MODE } from '@/constants/tracking'
import { formatDateTimeByLocale, useI18n, type MessageKey } from '@/i18n'
import { getApiErrorMessage } from '@/utils/errors'
import { instantEpochMs } from '@/utils/temporal'
import type { ApiImportForm, ApiImportModalVariant, DataTransferJob, ScheduledImport, WetrakrResult, WetrakrStatus } from '@/types/api'

const emit = defineEmits<{ (e: 'active'): void; (e: 'started', job: DataTransferJob): void }>()
const { t } = useI18n()

const status = ref<WetrakrStatus | null>(null)
const loading = ref(true)
const result = ref<WetrakrResult | null>(null)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const modalOpen = ref(false)
const requestedModal = ref<'settings' | 'sync'>('settings')

const connection = computed(() => status.value?.connection ?? null)
const variant = computed<ApiImportModalVariant>(() => (connection.value?.pending ? 'setup' : requestedModal.value))

const resultReasonKeys: Record<string, MessageKey> = {
  not_configured: 'wetrakr_api_not_configured',
  denied: 'wetrakr_result_denied',
  invalid_state: 'wetrakr_result_invalid_state',
  exchange_failed: 'wetrakr_result_exchange_failed',
}
const resultText = computed(() => {
  if (result.value?.kind === 'connected') return t('wetrakr_result_connected')
  if (result.value?.kind !== 'error') return ''
  const reasonKey = resultReasonKeys[result.value.reason]
  return t('wetrakr_result_error') + (reasonKey ? ` ${t(reasonKey)}` : '')
})

const modalText = computed(() => {
  if (variant.value === 'setup') {
    return { title: t('wetrakr_api_modal_title'), hint: t('wetrakr_api_modal_hint'), confirm: t('wetrakr_api_modal_confirm'), cancel: t('wetrakr_api_modal_cancel') }
  }
  if (variant.value === 'sync') {
    return { title: t('wetrakr_api_sync_now'), hint: t('wetrakr_api_sync_hint'), confirm: t('wetrakr_api_modal_confirm'), cancel: t('common_cancel') }
  }
  return { title: t('wetrakr_api_settings'), hint: t('wetrakr_api_settings_hint'), confirm: t('common_save'), cancel: t('common_cancel') }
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
const lastRun = computed(() => {
  const ran = (connection.value?.schedules ?? []).filter((schedule) => schedule.last_run_at)
  return ran.sort((a, b) => instantEpochMs(b.last_run_at!) - instantEpochMs(a.last_run_at!))[0] ?? null
})
const stateText = computed(() => {
  if (connection.value?.pending) return t('wetrakr_api_pending')
  if (connection.value?.needs_reconnect) return t('wetrakr_api_needs_reconnect')
  return t('wetrakr_api_active')
})
const stateClass = computed(() => {
  if (connection.value?.needs_reconnect || connection.value?.pending) return 'text-amber-400'
  return 'text-emerald-400'
})

watch(() => connection.value?.pending, (pending) => {
  if (pending) modalOpen.value = true
})

function toSchedules(schedules: ScheduledImport[]): ScheduledImport[] {
  return schedules.map(({ id, run_at, import_mode }) => ({ id, run_at, import_mode }))
}

async function loadStatus() {
  try {
    status.value = await trackingAPI.getWetrakrStatus()
    if (status.value.connection) emit('active')
  } catch {
    status.value = null
  } finally {
    loading.value = false
  }
}

/** Reads the outcome WeTrakr's redirect left in the URL, then removes it. */
function readRedirectResult() {
  const url = new URL(window.location.href)
  const kind = url.searchParams.get('wetrakr')
  if (kind !== 'configure' && kind !== 'connected' && kind !== 'error') return
  result.value = { kind, reason: url.searchParams.get('reason') || '' }
  url.searchParams.delete('wetrakr')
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
    error.value = getApiErrorMessage(e, t(fallback))
    return false
  } finally {
    busy.value = false
    void loadStatus()
  }
}

const startImport = (request: () => Promise<DataTransferJob>) => run(async () => {
  const job = await request()
  notice.value = t('wetrakr_api_notice_started')
  emit('started', job)
}, 'wetrakr_api_error_confirm')

function saveSchedules(schedules: ScheduledImport[]) {
  const unchanged = JSON.stringify(toSchedules(schedules)) === JSON.stringify(toSchedules(connection.value?.schedules ?? []))
  if (unchanged) return Promise.resolve(true)
  return run(async () => {
    await trackingAPI.updateWetrakrSettings({ schedules })
  }, 'wetrakr_api_error_save')
}

const disconnect = () => run(async () => {
  await trackingAPI.disconnectWetrakr()
}, 'wetrakr_api_error_disconnect')

const cancelSetup = async () => {
  if (await disconnect()) modalOpen.value = false
}

const connect = () => run(async () => {
  const { authorize_url } = await trackingAPI.authorizeWetrakr()
  window.location.assign(authorize_url)
}, 'wetrakr_api_error_connect')

function openModal(kind: 'settings' | 'sync') {
  requestedModal.value = kind
  error.value = ''
  modalOpen.value = true
}

function submit({ frequency, schedules }: ApiImportForm) {
  if (variant.value === 'settings') return saveSchedules(schedules)
  const [{ run_at, import_mode }] = schedules as [ScheduledImport]
  if (variant.value === 'sync') return startImport(() => trackingAPI.syncWetrakr(import_mode))
  return startImport(() => trackingAPI.confirmWetrakr({ frequency, run_at, import_mode }))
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
