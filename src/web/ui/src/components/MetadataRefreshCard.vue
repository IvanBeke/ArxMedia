<template>
  <div class="card p-4 space-y-2">
    <button
      v-if="canRefresh"
      type="button"
      class="btn-ghost text-xs border border-surface-200 bg-surface-100/70 hover:bg-surface-100 w-full"
      data-testid="refresh"
      :disabled="refreshing"
      @click="emit('refresh')"
    >
      {{ refreshing ? t('media_metadata_updating') : label }}
    </button>
    <p class="text-xs text-muted break-words">{{ t('media_metadata_last_update', { date: updatedAt }) }}</p>
  </div>
</template>

<script setup lang="ts">
import { useI18n } from '@/i18n'

withDefaults(defineProps<{ label: string; updatedAt: string; refreshing: boolean; canRefresh?: boolean }>(), { canRefresh: true })
const emit = defineEmits<{ refresh: [] }>()
const { t } = useI18n()
</script>
