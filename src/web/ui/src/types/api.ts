import type { MEDIA_TYPE, WATCH_ENTRY_MEDIA_TYPE } from '@/constants/tracking'
import type { WatchEntryStatus } from '@/types/tracking'

export type MediaType = (typeof MEDIA_TYPE)[keyof typeof MEDIA_TYPE]
export type WatchEntryMediaType = (typeof WATCH_ENTRY_MEDIA_TYPE)[keyof typeof WATCH_ENTRY_MEDIA_TYPE]
export type QueryValue = string | number | boolean | readonly (string | number | boolean)[] | null | undefined
export type QueryParams = Record<string, QueryValue>
export type ApiError = Record<string, unknown> & { detail?: string; non_field_errors?: string[]; status?: number }

export type Language = 'en' | 'es'

export interface User {
  id: number; username: string; email: string; bio: string; avatar: string | null; location: string
  website: string; preferred_region: string; language: Language; account_visibility: 'public' | 'private' | 'friends_only'
  followers_count: number; following_count: number
  is_staff: boolean; integrations: IntegrationFlags; created_at: string
}
export interface IntegrationFlags { radarr: boolean; sonarr: boolean; jellyfin: boolean }
export interface UserProfile extends User {
  permissions?: { can_view_activity: boolean; can_view_lists: boolean }
  recent_activity?: WatchEntry[]
  visible_lists?: Pick<CustomList, 'id' | 'name' | 'description' | 'item_count'>[]
  viewer_relationship?: { follows_you: boolean; is_friend: boolean; is_self: boolean; is_following: boolean }
}
export interface RatingStats { ratings_count: number; average_rating: number | null; rating_distribution: number[] }
export interface LibraryStats {
  show_statuses: Record<'plan_to_watch' | 'watching' | 'watched' | 'dropped', number>
  movie_statuses: Record<'plan_to_watch' | 'watched' | 'dropped', number>
  media_types: Record<'movie' | 'tv', number>
  watchlist_count: number
}
export interface WatchCountStats { movies_watched: number; episodes_watched: number }
export interface WatchTimeStats { movie_minutes: number; episode_minutes: number; watch_time_minutes: number }
export interface MonthlyStats { year: number; months: { month: string; movie_minutes: number; episode_minutes: number }[] }
export interface YearsStats { current_year: number; earliest_year: number | null }
export interface HabitsStats { movie: WatchHabits; episode: WatchHabits }
export interface WatchHabits { weekdays: number[]; hours: number[] }
export interface LoginPayload { username: string; password: string }
export interface RegisterPayload extends LoginPayload { email: string; password2: string; language?: Language }
export interface ProfileUpdatePayload { username?: string; email?: string; bio?: string; location?: string; website?: string; preferred_region?: string; language?: Language; account_visibility?: User['account_visibility'] }
export interface UserCard { id: number; username: string; bio: string; avatar: string | null; followers_count: number; following_count: number }
export interface PaginatedResponse<T> { count: number; next: string | null; previous: string | null; results: T[] }
export interface ReleaseNotification {
  id: number; media_type: MediaType; tmdb_id: number; season_number: number | null
  created_at: string; read: boolean; title: string; poster_url: string | null; release_date: string
}
export interface WatchRegion { code: string; name: string }
export interface Genre { id?: number; tmdb_id: number; name: string }
export interface SeasonProgress { watched_episodes?: number; total_episodes?: number; percent?: number }
export interface MediaUserStatus { status: WatchEntryStatus; watched_at?: string | null; status_changed_at?: string | null; rating?: number | null; progress?: SeasonProgress }
export interface MediaResult { id: number; media_type: MediaType; title?: string; name?: string; overview?: string; poster_path?: string | null; backdrop_path?: string | null; release_date?: string | null; first_air_date?: string | null; vote_average?: number; vote_count?: number; user_status?: MediaUserStatus }
export interface MediaSearchResponse { results: MediaResult[]; page: number; total_pages: number; total_results: number }
export interface PersonRole { credit_id?: string; character?: string; episode_count?: number }
export interface PersonJob { credit_id?: string; job?: string; episode_count?: number }
export interface Person { id: number; credit_id?: string; name: string; profile_path?: string | null; character?: string; job?: string; department?: string; total_episode_count?: number; roles?: PersonRole[]; jobs?: PersonJob[] }
export interface AggregateCredits { cast: Person[]; crew: Person[] }
export interface EpisodeCredits extends AggregateCredits { guest_stars: Person[] }
export interface PersonDetail { id: number; name: string; biography?: string; birthday?: string | null; deathday?: string | null; place_of_birth?: string | null; profile_path?: string | null; profile_url?: string | null; known_for_department?: string; popularity?: number; gender?: number | null; also_known_as?: string[]; external_ids?: ExternalIds }
export interface PersonCredit extends MediaResult { character?: string; job?: string; department?: string; credit_id?: string; episode_count?: number; first_credit_air_date?: string | null; popularity?: number }
export interface PersonCombinedCredits { cast: PersonCredit[]; crew: PersonCredit[] }
export interface PersonKnownFor { id: number; media_type?: string; title?: string; name?: string }
export interface PersonSearchResult { id: number; name: string; profile_path?: string | null; known_for_department?: string; popularity?: number; known_for?: PersonKnownFor[] }
export interface PersonSearchResponse { results: PersonSearchResult[]; page: number; total_pages: number; total_results: number }
export interface WatchProvider { provider_id: number; provider_name: string; logo_path: string | null; display_priority?: number }
export interface WatchProviders { region: string; link: string | null; flatrate: WatchProvider[]; rent: WatchProvider[]; buy: WatchProvider[]; free: WatchProvider[]; ads: WatchProvider[] }
export interface ExternalIds { imdb_id?: string | null; tvdb_id?: number | null; tvrage_id?: number | null; tvmaze_id?: number | null; wetrakr_id?: number | null; facebook_id?: string | null; instagram_id?: string | null; twitter_id?: string | null; wikidata_id?: string | null; youtube_id?: string | null; [key: string]: unknown }
export interface CollectionSummary { id: number; name: string; poster_path?: string | null; backdrop_path?: string | null }
export interface CollectionDetail extends CollectionSummary { overview: string; poster_url?: string | null; backdrop_url?: string | null; parts: MediaResult[] }
export interface Movie extends MediaResult { title: string; original_title: string; tmdb_id: number; genres: Genre[]; poster_url: string | null; backdrop_url: string | null; runtime: number | null; language: string; language_name: string; tagline: string; status: string; has_postcredits_scene: boolean; metadata_updated_at: string; watch_providers?: WatchProviders; collection?: CollectionSummary | null; external_ids?: ExternalIds }
export interface Episode { id: number; tmdb_id: number; episode_number: number; name: string; overview: string; still_path: string | null; still_url: string | null; air_date: string | null; air_time: string | null; broadcast_start: string | null; runtime: number | null; vote_average: number; vote_count: number; episode_type: string; external_ids?: ExternalIds; cast?: Person[]; guest_stars: Person[]; crew: Person[] }
export interface SeasonBrief { id: number; season_number: number; name: string; overview?: string; poster_path: string | null; poster_url: string | null; air_date: string | null; episode_count: number; vote_average?: number; vote_count?: number; progress?: SeasonProgress }
export interface Season extends SeasonBrief { tmdb_id: number; overview: string; episodes: Episode[]; show_name?: string; show_external_ids?: ExternalIds; vote_average?: number; vote_count?: number; credits?: AggregateCredits; external_ids?: ExternalIds; user_status?: MediaUserStatus }
export interface TVShow extends MediaResult { name: string; original_title: string; tmdb_id: number; genres: Genre[]; poster_url: string | null; backdrop_url: string | null; first_air_date: string | null; last_air_date: string | null; number_of_seasons: number; number_of_episodes: number; language: string; language_name: string; status: string; episode_runtime: number | null; metadata_updated_at: string; seasons: SeasonBrief[]; watch_providers?: WatchProviders; external_ids?: ExternalIds }
export interface WatchEntry { id: number; media_type: WatchEntryMediaType; tmdb_id: number; watched_at: string | null; season_number: number | null; episode_number: number | null; created_at: string; title: string; poster_path: string | null; poster_url: string | null; vote_average: number; show_name: string | null; episode_type: string; rating?: number | null }
export interface MediaCard { id: number; media_type: MediaType; tmdb_id: number; title: string; poster_path: string | null; poster_url: string | null; vote_average: number; release_date: string | null; user_status: MediaUserStatus | null; added_at: string }
export interface ShowProgressEpisode {
  season_number: number | null; episode_number: number | null; name: string | null; still_url: string | null
  air_date: string | null; episode_type: string | null; vote_average: number | null; vote_count: number | null
}
export interface ShowProgressItem extends Pick<MediaCard, 'tmdb_id' | 'poster_url' | 'vote_average'> {
  show_name: string; number_of_seasons: number | null; status: WatchEntryStatus; provider_status: string | null
  user_rating: number | null; genres: string[]; episode_runtime: number | null
  progress_percent: number | null; watched_episodes: number | null; total_episodes: number | null
  last_watched_at: string | null; started_at: string | null; episodes_left: number | null
  runtime_left_minutes: number | null; runtime_left_has_unknown: boolean; next_episode: ShowProgressEpisode | null
  last_watched_episode: Pick<ShowProgressEpisode, 'season_number' | 'episode_number'> | null
}
export interface Rating { id: number; media_type: MediaType; tmdb_id: number; score: number; created_at: string; updated_at: string }
export interface HeatmapEpisode { episode: number; rating: number }
export interface HeatmapSeason { season: number; episodes: HeatmapEpisode[] }
export interface ActivityItem {
  media_type: 'movie' | 'episode'
  tmdb_id: number
  title: string
  release_year?: number | null
  season_number?: number | null
  episode_number?: number | null
  episode_code?: string | null
}
export interface ActivityDay { date: string; count: number; items: ActivityItem[] }
export interface UserActivityHeatmap { days: ActivityDay[]; total: number }
export interface EpisodeWatchPayload { tmdb_id: number | string; season_number: number | string; episode_number: number | string; watched_at?: string | null }
export interface SeasonWatchPayload { tmdb_id: number | string; season_number: number | string; watched_at?: string }
export interface CustomList { id: number; username: string; name: string; description: string; privacy: 'public' | 'private'; item_count: number; collaborators: number[]; collaborator_users: UserCard[]; contains_item?: boolean; contains_item_id?: number | null; created_at: string; updated_at: string }
export interface ListItem extends MediaCard { custom_order: number }
export interface ListItemsResponse extends PaginatedResponse<ListItem> {
  total_runtime_minutes?: number
  counts?: { shows?: number; movies?: number }
  available_provider_statuses?: string[]
}
export type DataTransferStatus = 'pending' | 'processing' | 'awaiting_confirmation' | 'done' | 'failed' | 'cancelled'
export type DataTransferJobType = 'import' | 'export'
export type DataTransferSource = 'arxmedia' | 'trakt' | 'wetrakr' | 'yamtrack' | 'anilist'
export type DataTransferFormat = 'json' | 'csv' | 'zip'
export type DataImportMode = 'new_items' | 'update_existing' | 'mirror_imported_set'
export type ApiImportFrequency = 'once' | 'daily'
export interface ScheduledImport { id?: number; run_at: string; import_mode: DataImportMode }
export interface RecurrentImport extends ScheduledImport {
  id: number
  next_run_at: string | null
}
export type ApiImportProvider = 'wetrakr' | 'anilist'
export interface ApiImportConnection {
  pending: boolean
  needs_reconnect: boolean
  schedules: RecurrentImport[]
  last_run?: { at: string; error: string } | null
  access_expires_at?: string | null
  anilist_username?: string
  two_way_sync?: boolean
}
export interface WetrakrFailedSend {
  id: number; action: 'add_plays' | 'remove_plays' | 'move_play' | 'set_dropped' | 'remove_dropped' | 'set_rating'
  media_type: MediaType; tmdb_id: number; title: string; args: unknown[]; attempts: number; stopped: boolean
  last_error: string; created_at: string
}
export interface ApiImportSettings { frequency: ApiImportFrequency; run_at: string; import_mode: DataImportMode }
export interface ApiImportForm { frequency: ApiImportFrequency; schedules: ScheduledImport[] }
export interface ApiImportStatus { configured: boolean; connection: ApiImportConnection | null }
export interface ApiImportSettingsPayload { schedules: ScheduledImport[] }
export type ApiImportModalVariant = 'setup' | 'settings' | 'sync'
export interface ApiImportResult { kind: 'configure' | 'connected' | 'error'; reason: string }
export interface DataTransferFileReport { file: string; status: string; error?: string; records_seen?: number }
export interface DataTransferListItemDetail { media_type: string; tmdb_id: number; title?: string | null }
export interface DataTransferListDetail { name: string; privacy?: string; items: DataTransferListItemDetail[] }
export interface DataTransferWarning { code?: string; location?: { kind?: string; file?: string; row?: number; column?: string | number; record?: number; collection?: string; index?: number; field?: string }; message?: string }
export interface DataTransferReport {
  records_seen?: number; records_imported?: number; records_skipped?: number; records_unchanged?: number; deleted_total?: number; metadata_errors?: number
  summary?: { watch_history?: number; watchlist?: number; ratings?: number; lists?: number; anime?: number; manga?: number }
  deleted?: { watch_history?: number; watchlist?: number; ratings?: number; lists?: number; anime?: number; manga?: number }
  lists_created?: number; lists_updated?: number; list_items_seen?: number; list_items_created?: number; list_items_updated?: number; list_items_deleted?: number
  invalid_count?: number; unsupported_files?: number; unsupported_records?: number; resolved_episode_records?: number; unresolved_episode_records?: number; skipped_non_tmdb?: number
  skipped_unsupported_media_type?: number; skipped_invalid_status?: number; skipped_invalid_rating?: number; skipped_missing_tmdb_id?: number; files_failed?: number
  warnings?: DataTransferWarning[]; files?: DataTransferFileReport[]; list_details?: DataTransferListDetail[]
  [key: string]: unknown
}
export interface DataTransferJob {
  id: number; job_type: DataTransferJobType; status: DataTransferStatus; created_at: string; updated_at: string; processed_items: number; total_items: number; error_message?: string | null
  source?: DataTransferSource; data_format?: DataTransferFormat; import_mode?: DataImportMode; overwrite_existing?: boolean; output_url?: string | null; output_filename?: string | null
  metadata?: { summary?: DataTransferReport['summary']; pipeline?: { stage?: string }; report?: DataTransferReport } & DataTransferReport
}
export interface CalendarMovie { kind: 'movie'; date: string; tmdb_id: number; title: string; poster_url: string | null }
export interface CalendarEpisode { kind: 'episode'; date: string; tmdb_id: number; show_name: string; season_number: number; episode_number: number; episode_name: string; air_time: string; poster_url: string | null }
export type CalendarItem = CalendarMovie | CalendarEpisode
export interface WatchedEpisode { season_number: number | null; episode_number: number | null; watched_at: string | null }

export interface ArrOptions {
  root_folders: { path: string; free_space: number | null }[]
  quality_profiles: { id: number; name: string }[]
  tags: { id: number; label: string }[]
}
export interface ArrItemState { added: boolean; path?: string; monitored?: boolean; url?: string }
export type RadarrMinimumAvailability = 'announced' | 'inCinemas' | 'released'
export interface RadarrAddPayload {
  quality_profile_id: number; root_folder_path: string; minimum_availability: RadarrMinimumAvailability
  monitored: boolean; search_for_movie: boolean; tags: number[]
}
export interface ArrRemovePayload { delete_files: boolean; add_import_exclusion: boolean }
export type SonarrSeriesType = 'standard' | 'daily' | 'anime'
export type SonarrMonitor = 'all' | 'future' | 'missing' | 'existing' | 'recent' | 'pilot' | 'firstSeason' | 'lastSeason' | 'none'
export interface SonarrAddPayload {
  quality_profile_id: number; root_folder_path: string; series_type: SonarrSeriesType; monitor: SonarrMonitor
  monitored: boolean; season_folder: boolean; search_for_missing_episodes: boolean; tags: number[]
}
export interface JellyfinLinks { show_url: string | null; season_url: string | null; episode_url: string | null }
export interface JellyfinEpisodeRef { tmdb_id: number; season_number: number; episode_number: number }
export interface JellyfinEpisodeLink extends JellyfinEpisodeRef { url: string | null }
export type AniListMediaType = 'anime' | 'manga'
export type AnimeMangaStatus = 'planning' | 'current' | 'completed' | 'paused' | 'dropped' | 'repeating'
export interface AniListCard { anilist_id: number; media_type: AniListMediaType; format: string; title: string; subtitle: string; cover_url: string; year?: number | null; mean_score?: number | null; user_status?: AnimeMangaStatus | null; user_score?: number | null }
export interface AniListSearchResult extends AniListCard { year: number | null; count: number | null; mean_score: number | null; user_status: AnimeMangaStatus | null }
export interface AniListSearchResponse { results: AniListSearchResult[]; page: number; has_next: boolean }
export interface AniListMedia extends AniListCard {
  mal_id: number | null; status: string; description: string; banner_url: string
  start_date: string | null; end_date: string | null; season: string; season_year: number | null; year: number | null
  episodes: number | null; duration: number | null; chapters: number | null; volumes: number | null
  genres: string[]; mean_score: number | null; synced_at: string; anilist_url: string; mal_url: string | null
}
export interface AnimeMangaEntry {
  media: AniListMedia; status: AnimeMangaStatus; progress: number; progress_volumes: number; score: number | null
  started_on: string | null; completed_on: string | null; updated_at: string | null
}
export interface AniListRelation extends AniListCard { relation_type: string }
export interface AniListPerson { id: number; name: string; image_url: string; url: string; role: string }
export interface AniListCharacter extends AniListPerson { voice_actor: string }
export interface AniListDetail extends AniListMedia {
  relations: AniListRelation[]; recommendations: AniListCard[]; entry: AnimeMangaEntry | null
  characters: AniListCharacter[]; staff: AniListPerson[]; studios: string[]; source: string; native_title: string; popularity: number | null
}
export interface AnimeMangaTypeStats {
  total: number; statuses: Record<AnimeMangaStatus, number>; average_score: number | null
  score_distribution: { score: number; count: number }[]
}
export interface AnimeMangaStats {
  anime: AnimeMangaTypeStats & { episodes: number; minutes: number }
  manga: AnimeMangaTypeStats & { chapters: number; volumes: number }
}
