<template>
  <div v-if="open" class="fixed inset-0 z-[150] flex items-center justify-center p-4">
    <button type="button" class="absolute inset-0 bg-black/60" :aria-label="t('api_import_modal_close')" @click="emit('cancel')"></button>
    <div role="dialog" aria-modal="true" :aria-label="title" class="relative max-h-[calc(100vh-2rem)] w-full overflow-y-auto rounded-xl border border-surface-200 bg-surface p-5 shadow-xl" :class="variant === 'settings' ? 'max-w-2xl' : 'max-w-lg'">
      <h3 class="text-primary text-xl font-display font-semibold">{{ title }}</h3>
      <p class="mt-1 mb-4 text-sm text-muted">{{ hint }}</p>

      <div v-if="variant !== 'settings'" class="space-y-4">
        <template v-if="variant === 'setup'">
          <label class="block">
            <span class="mb-1 block text-xs uppercase tracking-wide text-muted">{{ t('api_import_frequency') }}</span>
            <select v-model="form.frequency" class="input rounded-md text-sm w-full">
              <option value="once">{{ t('api_import_once') }}</option>
              <option value="daily">{{ t('api_import_daily') }}</option>
            </select>
          </label>

          <label v-if="form.frequency !== 'once'" class="block">
            <span class="mb-1 block text-xs uppercase tracking-wide text-muted">{{ t('api_import_time') }}</span>
            <input v-model="form.schedules[0]!.run_at" type="time" class="input rounded-md text-sm w-full" required />
          </label>
        </template>

        <ImportModeSelector v-model="form.schedules[0]!.import_mode" />
      </div>

      <div v-else class="space-y-2">
        <div v-for="(schedule, index) in form.schedules" :key="index" class="flex flex-wrap items-center gap-2">
          <input v-model="schedule.run_at" type="time" class="input rounded-md text-sm w-auto" :aria-label="t('api_import_time')" required />
          <select v-model="schedule.import_mode" class="input rounded-md text-sm order-last w-full sm:order-none sm:w-auto sm:min-w-0 sm:flex-1" :aria-label="t('api_import_mode')">
            <option v-for="mode in IMPORT_MODE_OPTIONS" :key="mode.value" :value="mode.value">{{ t(mode.title) }}</option>
          </select>
          <button
            type="button"
            class="btn-ghost text-sm ml-auto sm:ml-0"
            :disabled="busy || form.schedules.length === 1"
            :aria-label="t('api_import_remove_time')"
            @click="form.schedules.splice(index, 1)"
          >
            X
          </button>
        </div>
        <button type="button" class="btn-ghost text-sm" :disabled="busy" @click="addSchedule">{{ t('api_import_add_time') }}</button>
      </div>

      <p v-if="duplicateTimes" role="alert" class="mt-3 text-xs text-red-400">{{ t('api_import_duplicate_time') }}</p>
      <p v-if="error" role="alert" class="mt-3 text-xs text-red-400">{{ error }}</p>

      <div class="mt-5 flex justify-end gap-2">
        <button type="button" class="btn-ghost text-sm" :disabled="busy" @click="emit('cancel')">{{ cancelLabel }}</button>
        <button type="button" class="btn-primary text-sm" :disabled="busy || incomplete || duplicateTimes" @click="confirm">{{ confirmLabel }}</button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, watch } from 'vue'
import ImportModeSelector from '@/components/ImportModeSelector.vue'
import { DATA_IMPORT_MODE, IMPORT_MODE_OPTIONS } from '@/constants/tracking'
import { useI18n } from '@/i18n'
import type { ApiImportForm, ApiImportModalVariant } from '@/types/api'

const props = defineProps<{
  open: boolean
  variant: ApiImportModalVariant
  title: string
  hint: string
  confirmLabel: string
  cancelLabel: string
  busy: boolean
  error: string
  initial: ApiImportForm
}>()
const emit = defineEmits<{ (e: 'confirm', value: ApiImportForm): void; (e: 'cancel'): void }>()
const { t } = useI18n()

const copy = (value: ApiImportForm): ApiImportForm => ({
  frequency: value.frequency,
  schedules: value.schedules.map((schedule) => ({ ...schedule })),
})
const form = reactive<ApiImportForm>(copy(props.initial))
watch(() => props.open, (isOpen) => {
  if (isOpen) Object.assign(form, copy(props.initial))
})

const times = computed(() => (form.frequency === 'once' ? [] : form.schedules.map((schedule) => schedule.run_at)))
const incomplete = computed(() => times.value.some((time) => !time))
const duplicateTimes = computed(() => new Set(times.value.filter(Boolean)).size < times.value.filter(Boolean).length)

function addSchedule() {
  form.schedules.push({ run_at: '', import_mode: DATA_IMPORT_MODE.UPDATE_EXISTING })
}

function confirm() {
  emit('confirm', copy(form))
}
</script>
