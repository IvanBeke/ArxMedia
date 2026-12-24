<template>
  <span class="badge text-[10px] font-medium" :class="badgeClass">
    {{ label }}
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { MEDIA_TYPE } from '@/constants/tracking'
import { useI18n } from '@/i18n'
import type { AniListMediaType, MediaType } from '@/types/api'

const props = withDefaults(defineProps<{
  mediaType?: MediaType | AniListMediaType
}>(), {
  mediaType: MEDIA_TYPE.MOVIE,
})

const { t } = useI18n()
const badges = computed(() => ({
  [MEDIA_TYPE.MOVIE]: { label: t('card_badge_movie'), class: 'bg-blue-500/80 text-blue-100' },
  [MEDIA_TYPE.TV]: { label: t('card_badge_show'), class: 'bg-brand-500/80 text-brand-100' },
  anime: { label: t('anilist_type_anime'), class: 'bg-rose-500/80 text-rose-100' },
  manga: { label: t('anilist_type_manga'), class: 'bg-emerald-600/80 text-emerald-100' },
}))
const label = computed(() => badges.value[props.mediaType].label)
const badgeClass = computed(() => badges.value[props.mediaType].class)
</script>
