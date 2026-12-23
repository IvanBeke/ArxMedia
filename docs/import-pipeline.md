# docs/import-pipeline.md - Tracking Import Architecture

This document describes the import architecture used by tracking data imports.

## Supported providers

- `arxmedia` (`zip`)
- `trakt` (`zip`)
- `wetrakr` (`zip`, `json` API snapshot; `json` is internal and rejected by the upload endpoint)
- `yamtrack` (`csv`)

Source and format compatibility is defined in `src/tracking/import_config.py` via
`IMPORT_SOURCE_FORMATS`.

## WeTrakr API sync

- Source dropdown on the WeTrakr card: ZIP file or API. API needs `WETRAKR_CLIENT_ID` (see `.env.example`).
- Connect uses OAuth redirect with PKCE: `POST /api/tracking/wetrakr/authorize/` then the callback at `/api/tracking/wetrakr/callback/` (register this URL with WeTrakr).
- The callback only stores the tokens in a `pending` connection and redirects to `/data?wetrakr=configure`. The page opens an options modal (frequency Once or Daily, time, import mode). Nothing is fetched before the user confirms with `POST /api/tracking/wetrakr/confirm/`; cancelling (`DELETE .../connection/`) revokes the token. The beat tick also revokes pending connections left unconfirmed for an hour.
- Data is fetched into a JSON snapshot (`data_format=json`) and sent through the normal prepare, confirm and apply stages. API runs have no preview and auto-confirm with the chosen import mode.
- **Once**: one full import; the connection is deleted on confirm and the token is revoked after the fetch.
- **Daily**: a `WetrakrConnection` holds the account link, and each daily time is a `RecurrentImport` row (`source`, time, mode, run state). Settings can add, edit and remove times (at least one, no duplicates). Beat task `tracking.dispatch_wetrakr_imports` (every 5 minutes) queues due runs in server time; a run is skipped while another WeTrakr import is active.
- **Sync now**: `POST .../sync/` with an import mode runs a full import immediately. It leaves the scheduled times' progress untouched, shares the `data_import` rate limit and answers `WETRAKR_SYNC_BUSY` while another WeTrakr import is active.
- **Full vs incremental**: `mirror_imported_set` always reads everything, with no `last_activities` check. Other modes read everything on each time's first run; after that `/sync/last_activities` decides which groups (tracking, ratings, favorites, lists) moved and only those are read with `from_date`, except favorites, which are read whole because their order is the row position. A run that reaches WeTrakr always creates a job, even when nothing moved. Lists locked on WeTrakr are not imported, and mirroring keeps their local copy.
- Stamps are committed only when the job finishes `done`; failed or cancelled jobs retry the same window.
- Imported lists are always private. Rows WeTrakr marks as `removed` are skipped, so removals on WeTrakr are applied only in mirror mode.
- Errors: `WETRAKR_NOT_CONFIGURED` (503) and `WETRAKR_SYNC_BUSY` (409). A rejected refresh token marks the connection as needing reconnect.

## Limits

Defined in `src/tracking/import_config.py`:

- Uploads larger than `MAX_IMPORT_UPLOAD_BYTES` (50 MB) are rejected with `400`.
- ZIP providers open archives through `open_import_zip`. Before anything is extracted, it fails the job when an archive has more than `MAX_IMPORT_ARCHIVE_ENTRIES` (1000) files, or more than `MAX_IMPORT_ARCHIVE_UNCOMPRESSED_BYTES` (250 MB) in total once extracted.
- Rate limits per user (`src/arxmedia/settings/api.py`): `data_import` 20/hour, `data_export` 10/hour, and `metadata_refresh` 60/hour. Exceeding one returns `429`.

## Unified flow

All providers follow the same lifecycle:

1. Upload import file (`POST /api/tracking/data/import/`)
2. Prepare task runs provider analysis
3. Job transitions to `awaiting_confirmation`
4. User selects `import_mode`
5. Confirm endpoint starts apply task
6. Apply task finishes job as `done` or `failed`

## Pattern mapping

- **State Machine**: `src/tracking/import_state_machine.py`
  - Centralized status transitions for prepare/confirm/apply/fail.
- **Strategy**: `src/tracking/tasks/provider_registry.py` + `src/tracking/tasks/providers/`
  - Provider-specific prepare/apply behavior is encapsulated per source.
- **Command**: `src/tracking/tasks/import_commands.py`
  - Orchestrates prepare and confirmation workflow units.

## Canonical job fields

- `source`: provider identity (`arxmedia`, `trakt`, `wetrakr`, `yamtrack`)
- `import_mode`: selected import behavior (`new_items`, `update_existing`, `mirror_imported_set`)
- `status`: lifecycle state
- `metadata`: report payload (summary, counters, provider-specific diagnostics)

Control state is not stored in metadata.

## Error contract

Import errors use machine-readable error codes from `src/tracking/import_errors.py`.

Current codes:

- `IMPORT_JOB_NOT_FOUND`
- `IMPORT_CONFIRM_NOT_ALLOWED`
- `IMPORT_NOT_READY`
- `IMPORT_MODE_INVALID`
- `IMPORT_SOURCE_UNSUPPORTED`
- `IMPORT_SOURCE_FORMAT_MISMATCH`
- `IMPORT_INVALID_STATE_TRANSITION`

API responses include `error_code` and a field-specific message.

## Task entrypoints

The provider-neutral Celery tasks in `src/tracking/tasks/import_pipeline.py` are:

- `tracking.prepare_import_job`: parse and analyze the upload
- `tracking.run_import_job`: start the confirmed import
- `tracking.sync_import_show_metadata`: sync one candidate show for episode resolution
- `tracking.dispatch_import_items`: resolve episodes and fan out one task per media item
- `tracking.process_media_item`: sync metadata for one item and apply its records
- `tracking.finish_import_job`: mirror deletions, reconcile statuses, write the report

No task waits on another. Each fan-out stage stores a `pending` counter in the job's
`metadata.pipeline`. Subtasks decrement it under a row lock, and the one that reaches
zero queues the next stage. A failed item still counts as finished, so the job always
completes.

Provider selection happens through `provider_registry.py`; the job's `source` and
`data_format` fields are validated before parsing. When a provider supplies
episode-level TMDB IDs, the pipeline resolves them through the local
`Episode.tmdb_id -> season.show.tmdb_id` relationship before applying watch
entries. Show metadata is synchronized in a bounded pre-resolution phase using
only show TMDB IDs present in the source.

## Notes for future providers

To add a new provider:

1. Add source and format mapping in `import_config.py`
2. Implement provider functions under `src/tracking/tasks/providers/`
3. Register provider in `provider_registry.py`
4. Wire task wrappers if new queue names are needed
5. Add tests for prepare, confirm, apply, and error handling
