<template>
  <div class="flex items-start gap-2">
    <div class="w-[50px] flex-shrink-0 overflow-hidden rounded-sm bg-surface-200">
      <img v-if="item.cover_url" :src="item.cover_url" :alt="item.title" class="block w-full h-auto" loading="lazy" />
      <div v-else class="h-[75px] w-full"></div>
    </div>
    <div class="min-w-0 flex-1">
      <p class="truncate text-sm text-primary">{{ item.title }}</p>
      <div class="mt-0.5 flex items-center gap-1 text-[11px] text-muted">
        <span>{{ anilistDetails(item, t) }}</span>
        <template v-if="item.user_status">
          <span>•</span>
          <span class="truncate">{{ animeMangaStatusLabel(item.user_status, item.media_type, t) }}</span>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useI18n } from '@/i18n'
import { anilistDetails, animeMangaStatusLabel } from '@/utils/animeManga'
import type { AniListSearchResult } from '@/types/api'

defineProps<{ item: AniListSearchResult }>()
const { t } = useI18n()
</script>
