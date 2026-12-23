<template>
  <div class="space-y-3" role="radiogroup" :aria-label="t('api_import_mode')">
    <button
      v-for="mode in IMPORT_MODE_OPTIONS"
      :key="mode.value"
      type="button"
      role="radio"
      :aria-checked="modelValue === mode.value"
      class="w-full rounded-lg border p-4 text-left transition-colors"
      :class="modelValue === mode.value ? 'border-brand-500 bg-brand-500/10' : 'border-surface-200 bg-surface-100 hover:bg-surface-200'"
      @click="emit('update:modelValue', mode.value)"
    >
      <p class="text-xs uppercase tracking-wide text-muted">{{ t(mode.tag) }}</p>
      <p class="text-primary font-semibold mt-1">{{ t(mode.title) }}</p>
      <p class="text-xs text-muted mt-1">{{ t(mode.description) }}</p>
    </button>
  </div>
</template>

<script setup lang="ts">
import { IMPORT_MODE_OPTIONS } from '@/constants/tracking'
import { useI18n } from '@/i18n'
import type { DataImportMode } from '@/types/api'

defineProps<{ modelValue: DataImportMode }>()
const emit = defineEmits<{ (e: 'update:modelValue', value: DataImportMode): void }>()
const { t } = useI18n()
</script>
