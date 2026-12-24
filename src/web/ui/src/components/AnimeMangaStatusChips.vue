<template>
  <div class="flex flex-wrap gap-2" role="group" :aria-label="t('filter_bar_user_status')">
    <button
      v-for="status in ANIME_MANGA_STATUSES"
      :key="status"
      type="button"
      class="chip"
      :class="{ 'chip-active': modelValue.includes(status) }"
      :aria-pressed="modelValue.includes(status)"
      @click="toggle(status)"
    >
      {{ animeMangaStatusLabel(status, mediaType, t) }}
    </button>
  </div>
</template>

<script setup lang="ts">
import { useI18n } from '@/i18n'
import { ANIME_MANGA_STATUSES, animeMangaStatusLabel } from '@/utils/animeManga'
import type { AniListMediaType, AnimeMangaStatus } from '@/types/api'

const props = defineProps<{ mediaType: AniListMediaType; modelValue: AnimeMangaStatus[] }>()
const emit = defineEmits<{ 'update:modelValue': [value: AnimeMangaStatus[]] }>()
const { t } = useI18n()

function toggle(status: AnimeMangaStatus) {
  emit('update:modelValue', props.modelValue.includes(status)
    ? props.modelValue.filter((value) => value !== status)
    : [...props.modelValue, status])
}
</script>

<style scoped src="../assets/filterControls.css"></style>
