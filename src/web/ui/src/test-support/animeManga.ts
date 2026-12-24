import type { AniListDetail, AniListMedia, AnimeMangaEntry, AnimeMangaStats } from '@/types/api'

export function anilistMedia(overrides: Partial<AniListMedia> = {}): AniListMedia {
  return {
    anilist_id: 1, mal_id: 2, media_type: 'anime', format: 'TV', status: 'FINISHED', title: 'Cowboy Bebop', subtitle: 'Space Cowboy',
    description: 'Line one\nLine two', cover_url: '', banner_url: '', start_date: '2024-04-03', end_date: null, season: 'SPRING',
    season_year: 2024, year: 2024, episodes: 24, duration: 24, chapters: null, volumes: null, genres: ['Action'], mean_score: 86,
    synced_at: '2026-01-01T00:00:00Z', anilist_url: 'https://anilist.co/anime/1', mal_url: 'https://myanimelist.net/anime/2',
    ...overrides,
  }
}

export function animeMangaEntry(overrides: Partial<AnimeMangaEntry> = {}): AnimeMangaEntry {
  return {
    media: anilistMedia(), status: 'current', progress: 12, progress_volumes: 0, score: 8, started_on: '2026-01-02',
    completed_on: null, source_updated_at: null, updated_at: '2026-01-02T00:00:00Z',
    ...overrides,
  }
}

export function anilistDetail(overrides: Partial<AniListDetail> = {}): AniListDetail {
  return {
    ...anilistMedia(),
    relations: [{ anilist_id: 5, media_type: 'manga', format: 'NOVEL', title: 'The Novel', subtitle: '', cover_url: '', relation_type: 'SOURCE' }],
    recommendations: [],
    entry: animeMangaEntry(),
    characters: [{ id: 7, name: 'Spike Spiegel', image_url: '', url: 'https://anilist.co/character/1', role: 'MAIN', voice_actor: 'Koichi Yamadera' }],
    staff: [{ id: 8, name: 'Shinichiro Watanabe', image_url: '', url: 'https://anilist.co/staff/2', role: 'Director' }],
    studios: ['Sunrise'], source: 'LIGHT_NOVEL', native_title: 'カウボーイビバップ', popularity: 1000,
    ...overrides,
  }
}

export function animeMangaStats(): AnimeMangaStats {
  const statuses = { planning: 0, current: 0, completed: 0, paused: 0, dropped: 0, repeating: 0 }
  const score_distribution = Array.from({ length: 10 }, (_, index) => ({ score: index + 1, count: index === 7 ? 2 : 0 }))
  return {
    anime: { total: 2, statuses: { ...statuses, completed: 2 }, average_score: 8, score_distribution, episodes: 36, minutes: 150 },
    manga: { total: 0, statuses, average_score: null, score_distribution: [], chapters: 0, volumes: 0 },
  }
}
