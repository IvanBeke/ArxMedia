<template>
  <details ref="menuRef" class="relative control-menu">
    <summary class="control-trigger">
      <span class="inline-flex items-center gap-1.5">
        <ListFilter class="w-4 h-4" aria-hidden="true" />
        <span>{{ t('filter_bar_sorted_by') }}</span>
        <span class="text-primary">{{ currentLabel }}</span>
      </span>
      <ChevronDown class="w-4 h-4" aria-hidden="true" />
    </summary>
    <div class="control-panel right-0 w-56">
      <button v-for="option in options" :key="option.value" type="button" class="control-option" @click="select(option.value)">
        <span>{{ option.label }}</span>
        <Check v-if="modelValue === option.value" class="w-3.5 h-3.5 text-brand-400" aria-hidden="true" />
      </button>
    </div>
  </details>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onClickOutside } from '@vueuse/core'
import { Check, ChevronDown, ListFilter } from '@lucide/vue'
import { useI18n } from '@/i18n'

const props = defineProps<{ options: { value: string; label: string }[]; modelValue: string }>()
const emit = defineEmits<{ select: [value: string] }>()

const { t } = useI18n()
const menuRef = ref<HTMLDetailsElement | null>(null)
const currentLabel = computed(() => props.options.find((option) => option.value === props.modelValue)?.label || t('filter_bar_sort'))

const close = () => menuRef.value?.removeAttribute('open')
onClickOutside(menuRef, close)

function select(value: string) {
  close()
  emit('select', value)
}
</script>

<style scoped src="../assets/menuControls.css"></style>
<style scoped src="../assets/filterControls.css"></style>
