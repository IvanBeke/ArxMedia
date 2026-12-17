<template>
  <dialog
    ref="dialogRef"
    closedby="any"
    class="app-dialog w-full max-w-md rounded-xl border border-surface-200 bg-surface-100 p-0 text-primary"
    :aria-labelledby="titleId"
    @click="onDialogClick"
  >
    <div class="p-6">
      <h2 :id="titleId" class="text-lg font-display text-primary font-semibold">{{ t('dialog_rate_show_title', { show: showName }) }}</h2>
      <p class="mt-2 text-sm text-muted">{{ t('dialog_rate_show_message') }}</p>
      <fieldset :disabled="saving" class="mt-4 flex justify-center">
        <StarRating v-model="rating" @update:modelValue="submit" />
      </fieldset>
      <p v-if="saving" class="mt-2 text-center text-xs text-muted">{{ t('media_row_saving_rating') }}</p>
      <p v-else-if="error" role="alert" class="mt-2 text-center text-xs text-red-400">{{ error }}</p>
      <div class="mt-5">
        <button type="button" class="btn-ghost w-full" @click="close">{{ t('dialog_rate_show_skip') }}</button>
      </div>
    </div>
  </dialog>
</template>

<script setup lang="ts">
import { ref, useId } from 'vue'
import { trackingAPI } from '@/api'
import StarRating from '@/components/StarRating.vue'
import { closeOnDialogBackdropClick } from '@/composables/useDialogLightDismiss'
import { useI18n } from '@/i18n'
import { getApiErrorMessage } from '@/utils/errors'

type ShowTarget = { tmdbId: number; showName: string }

const emit = defineEmits<{ rated: [score: number] }>()
const { t } = useI18n()

const dialogRef = ref<HTMLDialogElement | null>(null)
const titleId = useId()
const tmdbId = ref(0)
const showName = ref('')
const rating = ref(0)
const saving = ref(false)
const error = ref('')

async function open(target: ShowTarget) {
  tmdbId.value = target.tmdbId
  showName.value = target.showName
  rating.value = 0
  error.value = ''
  dialogRef.value?.showModal()
  try {
    const existing = await trackingAPI.getRatings({ media_type: 'tv', tmdb_id: target.tmdbId })
    if (tmdbId.value === target.tmdbId && !rating.value) rating.value = existing.results[0]?.score ?? 0
  } catch {
    // Prefill is optional; the user can still rate.
  }
}

function close() {
  if (dialogRef.value?.open) dialogRef.value.close()
}

async function submit(score: number) {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    await trackingAPI.rate({ media_type: 'tv', tmdb_id: tmdbId.value, score })
    emit('rated', score)
    close()
  } catch (err: unknown) {
    error.value = getApiErrorMessage(err, t('media_row_rate_failed'))
  } finally {
    saving.value = false
  }
}

function onDialogClick(event: MouseEvent) {
  closeOnDialogBackdropClick(event, dialogRef.value)
}

defineExpose({ open })
</script>
