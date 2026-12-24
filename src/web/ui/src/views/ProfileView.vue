<template>
  <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
    <div v-if="loading">
      <div class="flex items-start gap-4 sm:gap-5 mb-6">
        <div class="h-16 w-16 shrink-0 skeleton rounded-full"></div>
        <div class="flex-1 space-y-2 pt-1">
          <div class="h-8 w-48 skeleton rounded-md"></div>
          <div class="h-5 w-64 max-w-full skeleton rounded-md"></div>
        </div>
      </div>
      <div class="h-20 skeleton rounded-lg mb-6"></div>
      <div class="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
        <div v-for="n in 4" :key="n" class="h-[74px] skeleton rounded-lg"></div>
      </div>
    </div>

    <template v-else-if="profile">
      <div class="flex flex-wrap items-start gap-4 sm:gap-5 mb-6">
        <UserAvatar :username="profile.username" :src="profile.avatar" size="lg" />
        <div class="min-w-0 flex-1">
          <h1 class="font-display text-2xl text-primary font-semibold">{{ profile.username }}</h1>
          <p v-if="profile.bio" class="text-gray-400 text-sm mt-1">{{ profile.bio }}</p>
          <div class="flex flex-wrap gap-2 mt-2 text-xs text-gray-500">
            <RouterLink
              :to="`/profile/${profile.username}/followers`"
              class="inline-flex items-center gap-1.5 rounded-full border border-surface-200 px-2.5 py-1 hover:border-brand-500/40 hover:bg-brand-500/10 hover:text-primary transition-colors"
            >
              <strong class="text-primary">{{ profile.followers_count }}</strong>
              <span>{{ t('profile_followers_count_label') }}</span>
              <ChevronRight class="w-3 h-3" aria-hidden="true" />
            </RouterLink>
            <RouterLink
              :to="`/profile/${profile.username}/following`"
              class="inline-flex items-center gap-1.5 rounded-full border border-surface-200 px-2.5 py-1 hover:border-brand-500/40 hover:bg-brand-500/10 hover:text-primary transition-colors"
            >
              <strong class="text-primary">{{ profile.following_count }}</strong>
              <span>{{ t('profile_following_count_label') }}</span>
              <ChevronRight class="w-3 h-3" aria-hidden="true" />
            </RouterLink>
            <span class="badge bg-surface-200 text-secondary text-[10px]">{{ visibilityLabel }}</span>
            <span v-if="profile.viewer_relationship?.follows_you" class="badge bg-surface-200 text-secondary text-[10px]">{{ t('profile_badge_follows_you') }}</span>
            <span v-if="profile.viewer_relationship?.is_friend && !profile.viewer_relationship?.is_self" class="badge bg-brand-500/20 text-brand-400 text-[10px]">{{ t('profile_badge_friend') }}</span>
          </div>
        </div>
        <div class="ml-auto shrink-0" v-if="!profile.viewer_relationship?.is_self && auth.isAuthenticated">
          <button @click="toggleFollow" class="btn-primary text-sm" :disabled="followLoading">{{ isFollowing ? t('profile_unfollow') : t('profile_follow') }}</button>
        </div>
      </div>

      <div class="card p-4 md:p-5 mb-6">
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
          <div>
            <p class="text-[11px] uppercase tracking-wide text-muted">{{ t('profile_about_joined') }}</p>
            <p class="text-secondary mt-1">{{ formatDateByLocale(profile.created_at) }}</p>
          </div>
          <div>
            <p class="text-[11px] uppercase tracking-wide text-muted">{{ t('profile_about_location') }}</p>
            <p class="text-secondary mt-1">{{ profile.location || '-' }}</p>
          </div>
        </div>
      </div>

      <div v-if="canViewContent" class="mb-6">
        <RouterLink :to="`/profile/${profile.username}/stats`" class="section-title mb-4 inline-flex items-center gap-1.5 hover:text-brand-400 transition-colors">
          <span>{{ t('stats_title') }}</span>
          <ChevronRight class="w-4 h-4" aria-hidden="true" />
        </RouterLink>
        <div v-if="watchCount.loading || watchTime.loading || ratings.loading" class="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div v-for="n in 4" :key="n" class="h-[74px] skeleton rounded-lg"></div>
        </div>
        <LoadError v-else-if="watchCount.error || watchTime.error || ratings.error" :message="t('error_load_stats')" @retry="retryFailed(watchCount, watchTime, ratings)" />
        <UserStatCards v-else-if="watchCount.data && watchTime.data && ratings.data" :watch-count="watchCount.data" :watch-time="watchTime.data" :ratings="ratings.data" />
      </div>

      <div class="border-b border-surface-200">
        <nav class="flex gap-6">
          <button @click="activeTab = 'activity'" class="pb-3 text-sm font-medium" :class="activeTab === 'activity' ? 'tab-active' : 'tab-inactive'">{{ t('profile_tab_activity') }}</button>
          <button @click="activeTab = 'lists'" class="pb-3 text-sm font-medium" :class="activeTab === 'lists' ? 'tab-active' : 'tab-inactive'">{{ t('profile_tab_lists') }}</button>
          <button @click="activeTab = 'anime'" class="pb-3 text-sm font-medium" :class="activeTab === 'anime' ? 'tab-active' : 'tab-inactive'">{{ t('anilist_type_anime') }}</button>
          <button @click="activeTab = 'manga'" class="pb-3 text-sm font-medium" :class="activeTab === 'manga' ? 'tab-active' : 'tab-inactive'">{{ t('anilist_type_manga') }}</button>
        </nav>
      </div>

      <div class="mt-6">
        <template v-if="!canViewContent">
          <div class="card p-6">
            <h3 class="text-primary font-medium">{{ t('profile_locked_title') }}</h3>
            <p class="text-sm text-muted mt-2">{{ lockedMessage }}</p>
          </div>
        </template>

        <template v-else-if="activeTab === 'activity'">
          <div class="card p-4 md:p-5 mb-6">
            <ActivityHeatmap :username="profile.username" />
          </div>
          <div v-if="profile.recent_activity?.length" class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
            <div v-for="entry in profile.recent_activity" :key="entry.id" class="group relative">
              <HistoryMediaCard
                :entry="entry"
                :link-to="getWatchEntryLink(entry)"
                :title-link-to="getWatchEntryTitleLink(entry)"
              />
            </div>
          </div>
          <div v-else class="card p-6 text-sm text-muted">{{ t('profile_empty_activity') }}</div>
        </template>

        <template v-else-if="activeTab === 'lists'">
          <div v-if="profile.visible_lists?.length" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            <RouterLink
              v-for="list in profile.visible_lists"
              :key="list.id"
              :to="`/lists/${list.id}`"
              class="card p-4 hover:bg-surface-200/50 transition-colors"
            >
              <h3 class="text-primary font-medium">{{ list.name }}</h3>
              <p class="text-gray-500 text-sm mt-1">{{ list.description || t('list_no_description') }}</p>
              <p class="text-gray-600 text-xs mt-2">{{ t('list_item_count', { count: list.item_count }) }}</p>
            </RouterLink>
          </div>
          <div v-else class="card p-6 text-sm text-muted">{{ t('profile_empty_lists') }}</div>
        </template>

        <ProfileAnimeMangaTab
          v-else-if="activeTab === 'anime' || activeTab === 'manga'"
          :key="`${profile.username}-${activeTab}`"
          :username="profile.username"
          :media-type="activeTab"
        />

      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { authAPI, statsAPI } from '@/api'
import ActivityHeatmap from '@/components/ActivityHeatmap.vue'
import HistoryMediaCard from '@/components/HistoryMediaCard.vue'
import LoadError from '@/components/LoadError.vue'
import ProfileAnimeMangaTab from '@/components/ProfileAnimeMangaTab.vue'
import UserAvatar from '@/components/UserAvatar.vue'
import UserStatCards from '@/components/UserStatCards.vue'
import { useAuthStore } from '@/stores/auth'
import { getWatchEntryLink, getWatchEntryTitleLink } from '@/utils/watchEntryLinks'
import { formatDateByLocale, useI18n } from '@/i18n'
import { usePageTitle } from '@/composables/usePageTitle'
import { retryFailed, useStatsSection } from '@/composables/useStatsSection'
import type { UserProfile } from '@/types/api'
import { ChevronRight } from '@lucide/vue'

const route = useRoute()
const auth = useAuthStore()
const { t } = useI18n()
const profile = ref<UserProfile | null>(null)
usePageTitle(() => profile.value?.username)
const loading = ref(true)
const followLoading = ref(false)
const activeTab = ref('activity')

const isFollowing = computed(() => !!profile.value?.viewer_relationship?.is_following)
const canViewContent = computed(() => {
  const permissions = profile.value?.permissions
  return !!(permissions?.can_view_activity || permissions?.can_view_lists)
})
const statsUsername = () => profile.value?.username ?? ''
const watchCount = useStatsSection(statsUsername, statsAPI.getWatchCount, { enabled: () => canViewContent.value })
const watchTime = useStatsSection(statsUsername, statsAPI.getWatchTime, { enabled: () => canViewContent.value })
const ratings = useStatsSection(statsUsername, statsAPI.getRatings, { enabled: () => canViewContent.value })
const visibilityLabel = computed(() => {
  const visibility = profile.value?.account_visibility
  if (visibility === 'private') return t('profile_visibility_private')
  if (visibility === 'friends_only') return t('profile_visibility_friends_only')
  return t('profile_visibility_public')
})
const lockedMessage = computed(() => {
  const visibility = profile.value?.account_visibility
  if (visibility === 'private') return t('profile_locked_private')
  if (visibility === 'friends_only') return t('profile_locked_description')
  return t('profile_locked_description')
})

async function loadProfile() {
  loading.value = true
  try {
    profile.value = await authAPI.getUser(String(route.params.username ?? ''))
  } finally {
    loading.value = false
  }
}

async function toggleFollow() {
  if (!auth.isAuthenticated || followLoading.value) return
  followLoading.value = true
  try {
    const data = await authAPI.follow(String(route.params.username ?? ''))
    if (profile.value?.viewer_relationship) {
      profile.value.viewer_relationship.is_following = !!data.following
      profile.value.viewer_relationship.is_friend = !!data.is_friend
    }
    if (profile.value) {
      profile.value.followers_count = data.followers_count
      profile.value.following_count = profile.value.following_count
    }
    await loadProfile()
  } finally {
    followLoading.value = false
  }
}

watch(
  () => route.params.username,
  async () => {
    activeTab.value = 'activity'
    await loadProfile()
  },
  { immediate: true }
)
</script>
