<template>
  <button
    type="button"
    class="control-trigger direction-trigger"
    :title="direction === 'asc' ? t('filter_bar_ascending') : t('filter_bar_descending')"
    :aria-label="direction === 'asc' ? t('filter_bar_sorting_ascending') : t('filter_bar_sorting_descending')"
    @click="emit('change', direction === 'asc' ? 'desc' : 'asc')"
  >
    <span class="inline-flex items-center gap-1.5">
      <ArrowDownNarrowWide v-if="direction === 'asc'" class="w-4 h-4" :stroke-width="2" aria-hidden="true" />
      <ArrowDownWideNarrow v-else class="w-4 h-4" :stroke-width="2" aria-hidden="true" />
      <span>{{ direction === 'asc' ? t('filter_bar_direction_asc') : t('filter_bar_direction_desc') }}</span>
    </span>
  </button>
</template>

<script setup lang="ts">
import { ArrowDownNarrowWide, ArrowDownWideNarrow } from '@lucide/vue'
import { useI18n } from '@/i18n'

defineProps<{ direction: 'asc' | 'desc' }>()
const emit = defineEmits<{ change: [direction: 'asc' | 'desc'] }>()
const { t } = useI18n()
</script>

<style scoped src="../assets/filterControls.css"></style>
