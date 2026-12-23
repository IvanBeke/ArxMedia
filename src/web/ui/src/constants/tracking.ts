import type { MessageKey } from '@/i18n'
import type { DataImportMode } from '@/types/api'

export const MEDIA_TYPE = Object.freeze({
  MOVIE: 'movie',
  TV: 'tv',
} as const)

export const WATCH_ENTRY_MEDIA_TYPE = Object.freeze({
  MOVIE: 'movie',
  EPISODE: 'episode',
} as const)

export const WATCH_ENTRY_STATUS = Object.freeze({
  NONE: 'none',
  WATCHED: 'watched',
  WATCHING: 'watching',
  PLAN_TO_WATCH: 'plan_to_watch',
  DROPPED: 'dropped',
} as const)

export const LIST_PRIVACY = Object.freeze({
  PUBLIC: 'public',
  PRIVATE: 'private',
} as const)

export const ACCOUNT_VISIBILITY = Object.freeze({
  PUBLIC: 'public',
  PRIVATE: 'private',
  FRIENDS_ONLY: 'friends_only',
} as const)

export const DATA_TRANSFER_FORMAT = Object.freeze({
  JSON: 'json',
  CSV: 'csv',
  ZIP: 'zip',
} as const)

export const DATA_TRANSFER_STATUS = Object.freeze({
  PENDING: 'pending',
  PROCESSING: 'processing',
  AWAITING_CONFIRMATION: 'awaiting_confirmation',
  DONE: 'done',
  FAILED: 'failed',
  CANCELLED: 'cancelled',
} as const)

export const DATA_IMPORT_MODE = Object.freeze({
  NEW_ITEMS: 'new_items',
  UPDATE_EXISTING: 'update_existing',
  MIRROR_IMPORTED_SET: 'mirror_imported_set',
} as const)

export const IMPORT_MODE_OPTIONS: ReadonlyArray<{ value: DataImportMode; tag: MessageKey; title: MessageKey; description: MessageKey }> = [
  { value: DATA_IMPORT_MODE.NEW_ITEMS, tag: 'data_transfer_mode_safe_tag', title: 'data_transfer_mode_new_items_title', description: 'data_transfer_mode_new_items_desc' },
  { value: DATA_IMPORT_MODE.UPDATE_EXISTING, tag: 'data_transfer_mode_recommended_tag', title: 'data_transfer_mode_update_existing_title', description: 'data_transfer_mode_update_existing_desc' },
  { value: DATA_IMPORT_MODE.MIRROR_IMPORTED_SET, tag: 'data_transfer_mode_advanced_tag', title: 'data_transfer_mode_mirror_title', description: 'data_transfer_mode_mirror_desc' },
]
