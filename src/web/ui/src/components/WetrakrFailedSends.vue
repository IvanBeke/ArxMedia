<template>
  <section class="card p-5">
    <h2 class="text-primary font-semibold text-xl mb-3">{{ t('wetrakr_failed_title') }}</h2>
    <p v-if="error" role="alert" class="text-xs text-red-400 mb-2">{{ error }}</p>
    <p v-if="loading" class="text-sm text-muted">{{ t('api_import_loading') }}</p>
    <div v-else-if="entries.length" class="space-y-3">
      <div v-for="entry in entries" :key="entry.id" class="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-surface-200 bg-surface-100 p-3">
        <div class="min-w-0 flex-1">
          <p class="text-sm text-primary">
            {{ entry.title || `TMDB ${entry.tmdb_id}` }}
            <span class="text-secondary">· {{ actionText(entry) }}</span>
          </p>
          <p class="mt-1 flex gap-1 whitespace-nowrap text-xs text-muted">
            <span>{{ formatDateTimeByLocale(entry.created_at) }} ·</span>
            <template v-if="entry.last_error">
              <span class="truncate text-red-400" :title="entry.last_error">{{ entry.last_error }}</span>
              <span>·</span>
            </template>
            <span>{{ t('wetrakr_failed_attempts', { count: entry.attempts }) }}</span>
          </p>
        </div>
        <div class="flex items-center gap-3">
          <span class="text-xs font-semibold uppercase tracking-wide" :class="entry.stopped ? 'text-red-400' : 'text-amber-400'">
            {{ entry.stopped ? t('wetrakr_failed_stopped') : t('wetrakr_failed_retrying') }}
          </span>
          <button type="button" class="btn-primary text-sm" :disabled="sendingIds.includes(entry.id)" @click="retry(entry.id)">
            {{ sendingIds.includes(entry.id) ? t('wetrakr_failed_sending') : t('wetrakr_failed_retry') }}
          </button>
          <button type="button" class="btn-ghost px-2 border-red-500/40 text-red-300 hover:bg-red-500/10" :disabled="sendingIds.includes(entry.id)" :title="t('wetrakr_failed_delete')" :aria-label="t('wetrakr_failed_delete')" @click="askDelete(entry.id)">
            <Trash2 class="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      </div>
    </div>
    <p v-else-if="!error" class="text-sm text-muted">{{ t('wetrakr_failed_empty') }}</p>
    <ConfirmDialog
      ref="deleteDialog"
      :title="t('wetrakr_failed_delete_title')"
      :message="t('wetrakr_failed_delete_message')"
      :confirm-label="t('wetrakr_failed_delete')"
      :loading="deleting"
      @confirm="confirmDelete"
    />
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { Trash2 } from '@lucide/vue'
import { trackingAPI } from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { useUnwatchConfirm } from '@/composables/useUnwatchConfirm'
import { MEDIA_TYPE } from '@/constants/tracking'
import { formatDateTimeByLocale, useI18n } from '@/i18n'
import { getApiErrorMessage } from '@/utils/errors'
import type { WetrakrFailedSend } from '@/types/api'

const props = defineProps<{ clearedKey?: number }>()
const { t } = useI18n()

const entries = ref<WetrakrFailedSend[]>([])
const loading = ref(true)
const error = ref('')
const sendingIds = ref<number[]>([])

/** Season and episode pairs of the plays the entry carries, as codes. */
function episodeCodes({ action, media_type, args }: WetrakrFailedSend): string {
  if (media_type !== MEDIA_TYPE.TV || action === 'set_dropped' || action === 'set_rating') return ''
  const plays = (action === 'move_play' ? [args] : args[0]) as [number, number][]
  const pad = (value: number) => String(value).padStart(2, '0')
  return plays.map(([season, episode]) => `S${pad(season)}E${pad(episode)}`).join(', ')
}

function actionText(entry: WetrakrFailedSend): string {
  if (entry.action === 'set_rating') return t('wetrakr_failed_rating', { score: entry.args[0] as number })
  if (entry.action === 'set_dropped') return t('wetrakr_failed_dropped')
  if (entry.action === 'remove_dropped') return t('wetrakr_failed_undropped')
  const label = {
    add_plays: t('wetrakr_failed_watched'),
    remove_plays: t('wetrakr_failed_unwatched'),
    move_play: t('wetrakr_failed_date_change'),
  }[entry.action]
  const codes = episodeCodes(entry)
  return codes ? `${label} (${codes})` : label
}

async function load() {
  try {
    entries.value = await trackingAPI.getWetrakrFailedSends()
    error.value = ''
  } catch (e) {
    error.value = getApiErrorMessage(e, t('wetrakr_failed_error_load'))
  } finally {
    loading.value = false
  }
}

async function retry(id: number) {
  sendingIds.value.push(id)
  try {
    const failed = await trackingAPI.retryWetrakrSend(id)
    if (failed) {
      entries.value = entries.value.map((entry) => (entry.id === id ? failed : entry))
    } else {
      entries.value = entries.value.filter((entry) => entry.id !== id)
    }
    error.value = ''
  } catch (e) {
    error.value = getApiErrorMessage(e, t('wetrakr_failed_error_retry'))
  } finally {
    sendingIds.value = sendingIds.value.filter((sending) => sending !== id)
  }
}

const { confirmDialog: deleteDialog, removing: deleting, open: askDelete, onConfirm: confirmDelete } = useUnwatchConfirm<number>({
  emit: () => void load(),
  perform: async (id) => {
    try {
      await trackingAPI.deleteWetrakrSend(id)
      return true
    } catch (e) {
      error.value = getApiErrorMessage(e, t('wetrakr_failed_error_delete'))
      return false
    }
  },
})

watch(() => props.clearedKey, () => {
  entries.value = []
})
onMounted(() => void load())
</script>
