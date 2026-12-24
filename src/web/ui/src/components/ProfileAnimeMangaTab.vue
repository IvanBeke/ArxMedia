<template>
  <div class="space-y-4">
    <div v-if="locked" class="card p-6 text-sm text-muted">{{ t('profile_locked_title') }}</div>
    <template v-else>
      <AnimeMangaStatusChips :media-type="mediaType" :model-value="statuses" @update:model-value="setStatuses" />

      <div v-if="loading" class="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div v-for="n in 4" :key="n" class="h-40 rounded-lg skeleton"></div>
      </div>
      <LoadError v-else-if="failed" :message="t('anime_manga_load_failed')" @retry="load" />
      <template v-else-if="rows.length">
        <div class="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <AnimeMangaRow v-for="entry in rows" :key="entry.media.anilist_id" :entry="entry" />
        </div>
        <PaginationControls :page="page" :count="count" :loaded-count="rows.length" @go="goToPage" />
      </template>
      <p v-else class="card p-6 text-sm text-muted">{{ t('anime_manga_empty') }}</p>
    </template>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { trackingAPI } from '@/api'
import AnimeMangaRow from '@/components/AnimeMangaRow.vue'
import AnimeMangaStatusChips from '@/components/AnimeMangaStatusChips.vue'
import LoadError from '@/components/LoadError.vue'
import PaginationControls from '@/components/PaginationControls.vue'
import { isAbortError, useLatestRequest } from '@/composables/useLatestRequest'
import { useI18n } from '@/i18n'
import type { AniListMediaType, AnimeMangaEntry, AnimeMangaStatus, ApiError } from '@/types/api'

const props = defineProps<{ username: string; mediaType: AniListMediaType }>()
const { t } = useI18n()
const rows = ref<AnimeMangaEntry[]>([])
const count = ref(0)
const page = ref(1)
const statuses = ref<AnimeMangaStatus[]>([])
const loading = ref(true)
const failed = ref(false)
const locked = ref(false)
const latestRequest = useLatestRequest()

async function load() {
  const signal = latestRequest.next()
  loading.value = true
  failed.value = false
  try {
    const data = await trackingAPI.getAnimeManga({
      username: props.username,
      media_type: props.mediaType,
      page: page.value,
      ...(statuses.value.length ? { status: statuses.value } : {}),
    }, { signal })
    rows.value = data.results
    count.value = data.count
  } catch (error) {
    if (isAbortError(error)) return
    if ((error as ApiError).status === 403) locked.value = true
    else failed.value = true
  }
  loading.value = false
}

function setStatuses(value: AnimeMangaStatus[]) {
  statuses.value = value
  page.value = 1
  void load()
}

function goToPage(value: number) {
  page.value = value
  void load()
}

onMounted(load)
</script>
