<template>
  <button type="button" class="control-trigger">
    <span class="inline-flex items-center gap-1.5">
      <Funnel class="w-4 h-4" aria-hidden="true" />
      <span>{{ label }}</span>
      <span v-if="count" class="control-count">{{ count }}</span>
    </span>
    <ChevronDown class="w-4 h-4" aria-hidden="true" />
  </button>
</template>

<script setup lang="ts">
import { ChevronDown, Funnel } from '@lucide/vue'

defineProps<{ label: string; count: number }>()
</script>

<style scoped src="../assets/filterControls.css"></style>
