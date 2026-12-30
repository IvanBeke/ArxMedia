<template>
  <div v-if="links.length" class="flex flex-wrap items-center gap-2">
    <span class="text-xs text-gray-500 uppercase tracking-wider mr-1">{{ t('external_links_more_info') }}</span>
    <a
      v-for="link in links"
      :key="link.label"
      :href="link.url"
      target="_blank"
      rel="noopener"
      class="px-2.5 py-1 rounded-md text-xs border border-surface-200 text-muted hover:text-primary hover:bg-surface-200 transition-colors"
    >
      {{ link.label }}
    </a>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from '@/i18n'

const props = withDefaults(defineProps<{
  tmdbUrl?: string | null
  tvmazeUrl?: string | null
  imdbUrl?: string | null
  anilistUrl?: string | null
  malUrl?: string | null
  wetrakrUrl?: string | null
}>(), { tmdbUrl: null, tvmazeUrl: null, imdbUrl: null, anilistUrl: null, malUrl: null, wetrakrUrl: null })

const { t } = useI18n()
const links = computed(() => [
  { label: 'TMDB', url: props.tmdbUrl },
  { label: 'TVMaze', url: props.tvmazeUrl },
  { label: 'IMDb', url: props.imdbUrl },
  { label: 'WeTrakr', url: props.wetrakrUrl },
  { label: 'AniList', url: props.anilistUrl },
  { label: 'MyAnimeList', url: props.malUrl },
].filter((link): link is { label: string; url: string } => Boolean(link.url)))
</script>
