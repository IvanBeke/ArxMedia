import { WATCH_ENTRY_STATUS } from '@/constants/tracking'
import type { MessageKey, useI18n } from '@/i18n'
import type { AniListCard, AniListMediaType, AniListSearchResult, AnimeMangaStatus } from '@/types/api'

type Translate = ReturnType<typeof useI18n>['t']

export const ANIME_MANGA_BADGE_STATUSES = {
  current: WATCH_ENTRY_STATUS.WATCHING,
  planning: WATCH_ENTRY_STATUS.PLAN_TO_WATCH,
  completed: WATCH_ENTRY_STATUS.WATCHED,
  dropped: WATCH_ENTRY_STATUS.DROPPED,
  paused: 'paused',
  repeating: WATCH_ENTRY_STATUS.WATCHING,
} as const satisfies Record<AnimeMangaStatus, string>

export const ANIME_MANGA_STATUS_CLASSES: Record<AnimeMangaStatus, string> = {
  current: 'status-watching',
  planning: 'status-default',
  completed: 'status-watched',
  dropped: 'status-dropped',
  paused: 'status-default',
  repeating: 'status-watching',
}

export const ANIME_MANGA_STATUSES: readonly AnimeMangaStatus[] = ['planning', 'current', 'completed', 'paused', 'dropped', 'repeating']

const STATUS_KEYS: Record<AniListMediaType, Record<AnimeMangaStatus, MessageKey>> = {
  anime: {
    planning: 'status_plan_to_watch',
    current: 'watch_action_watching',
    completed: 'watch_action_watched',
    paused: 'anime_manga_status_paused',
    dropped: 'watch_action_dropped',
    repeating: 'anime_status_repeating',
  },
  manga: {
    planning: 'manga_status_planning',
    current: 'manga_status_current',
    completed: 'manga_status_completed',
    paused: 'anime_manga_status_paused',
    dropped: 'watch_action_dropped',
    repeating: 'manga_status_repeating',
  },
}

const FORMAT_KEYS: Record<string, MessageKey> = {
  TV: 'anilist_format_tv',
  TV_SHORT: 'anilist_format_tv_short',
  MOVIE: 'anilist_format_movie',
  SPECIAL: 'anilist_format_special',
  OVA: 'anilist_format_ova',
  ONA: 'anilist_format_ona',
  MUSIC: 'anilist_format_music',
  MANGA: 'anilist_type_manga',
  NOVEL: 'anilist_format_novel',
  ONE_SHOT: 'anilist_format_one_shot',
}

const RELATION_KEYS: Record<string, MessageKey> = {
  ADAPTATION: 'anilist_relation_adaptation',
  PREQUEL: 'anilist_relation_prequel',
  SEQUEL: 'anilist_relation_sequel',
  PARENT: 'anilist_relation_parent',
  SIDE_STORY: 'anilist_relation_side_story',
  CHARACTER: 'anilist_relation_character',
  SUMMARY: 'anilist_relation_summary',
  ALTERNATIVE: 'anilist_relation_alternative',
  SPIN_OFF: 'anilist_relation_spin_off',
  SOURCE: 'anilist_relation_source',
  COMPILATION: 'anilist_relation_compilation',
  CONTAINS: 'anilist_relation_contains',
  SAME_UNIVERSE: 'anilist_relation_same_universe',
}

export const anilistRelationLabel = (relation: string, t: Translate) => t(RELATION_KEYS[relation] ?? 'anilist_relation_other')

export const animeMangaStatusLabel = (status: AnimeMangaStatus, mediaType: AniListMediaType, t: Translate) => t(STATUS_KEYS[mediaType][status])

export const anilistFormatLabel = (format: string, mediaType: AniListMediaType, t: Translate) => t(FORMAT_KEYS[format] ?? `anilist_type_${mediaType}`)

/** Format, and for search results also year, episode or chapter count and mean score. */
export function anilistDetails(item: AniListCard & Partial<AniListSearchResult>, t: Translate): string {
  return [
    anilistFormatLabel(item.format, item.media_type, t),
    item.year,
    item.count ? t(item.media_type === 'anime' ? 'anilist_episodes_count' : 'anilist_chapters_count', { count: item.count }) : '',
    item.mean_score ? `${item.mean_score}%` : '',
  ].filter(Boolean).join(' · ')
}

export const anilistLink = (media: { media_type: AniListMediaType; anilist_id: number }) => `/${media.media_type}/${media.anilist_id}`
