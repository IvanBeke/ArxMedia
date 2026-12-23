# ArxMedia

ArxMedia is a self-hosted media tracking app built with Django REST Framework and Vue 3.

## What it does

- Search movies and TV shows via TMDB (with people, collections, and recommendations)
- Track watch history, ratings, reviews, and episode progress
- Manage a watchlist and custom lists (private, shared, public)
- Follow users and see social activity (with account visibility controls)
- See a dashboard of what to watch next, a calendar, activity heatmaps and a detailed stats page (watch time, ratings, library breakdowns, when you watch)
- Import from Trakt/WeTrakr/Yamtrack/ArxMedia backups, export full backups
- Installable PWA with offline support

## Stack

- Backend: Django 6.1, Django REST Framework 3.18, session auth
- Frontend: Vue 3.5, Pinia 4, Vue Router 5, Tailwind CSS v4
- Runtime: Python 3.14, Node 26 (pnpm 12)
- Data: PostgreSQL 17 via `DATABASE_URL` (SQLite when `DATABASE_URL` is empty)
- Services: Redis 7, Celery worker, Celery beat
- Tooling: pytest, Vitest, `vite-plugin-pwa`, ruff, mypy

## Quick start (Docker)

1. Get a free TMDB API key at `https://www.themoviedb.org/settings/api`.
2. Copy `.env.example` to `.env` and set `TMDB_API_KEY`. For local dev keep
   `DEBUG=True` and `DJANGO_VITE_DEV_MODE=True` (the example defaults);
   `.env` values override the compose-file defaults.
3. Configure Django-Vite mode by environment:
   - Development: `DJANGO_VITE_DEV_MODE=True` (with `DJANGO_VITE_DEV_SERVER_PROTOCOL/HOST/PORT` matching your Vite dev server).
   - Production: `DJANGO_VITE_DEV_MODE=False` (Django serves built assets from `src/web/static/web`).
4. Start the stack and run migrations.

```bash
cp .env.example .env
# edit .env (at minimum: SECRET_KEY, TMDB_API_KEY, FERNET_KEY, DB password values)

# plain `up` auto-builds images that don't exist yet
docker compose up -d
docker compose exec app python manage.py migrate
docker compose exec app python manage.py createsuperuser  # optional
```

App URL: `http://localhost:8000`

## Key paths

- Django settings: `src/arxmedia/settings/` (package: `base`, `security`, `django_core`, `database`, `static_media`, `api`, `integrations`, `caching`, `celery`, `logging_conf`)
- Django URLs: `src/arxmedia/urls.py`
- Backend apps: `src/accounts`, `src/media`, `src/tracking`, `src/notifications`, `src/social`, `src/my_calendar`, `src/integrations`, `src/web`
- UI source: `src/web/ui/src`
- Built UI assets: `src/web/static/web`

## API base routes

- `/api/auth/`
- `/api/media/`
- `/api/tracking/`
- `/api/notifications/`
- `/api/social/`
- `/api/calendar/`
- `/api/integrations/`

All non-API routes fall back to the SPA.

## Useful commands

```bash
# verify harness and environment
./init.sh

# check services
docker compose ps

# show migration state
docker compose exec app python manage.py showmigrations

# run a Django command
docker compose exec app python manage.py <command>

# run focused tests
docker compose exec app uv run --extra dev pytest

# lint and types (backend)
docker compose exec app uv run ruff check . --fix
docker compose exec app uv run mypy .

# run UI tests
docker compose exec ui sh -lc "pnpm test"

# add a backend dependency (updates pyproject.toml + uv.lock)
docker compose exec app uv add <package>

# add a frontend dependency (updates package.json + pnpm-lock.yaml)
docker compose exec ui sh -lc "pnpm add <package>"

# regenerate backend lockfile (uv.lock)
docker compose exec app uv lock

# build UI production assets
docker compose exec ui sh -lc "pnpm install && pnpm build"

# typecheck the UI
docker compose exec ui sh -lc "pnpm typecheck"
```

## Dependencies

Backend dependencies are baked into the `app`/`worker`/`beat` images at build time, while source code is bind-mounted from the host. In practice:

- Routine starts and Python/UI code changes need **no rebuild**: `docker compose up -d`.
- After changing `pyproject.toml`, `uv.lock`, or the `Dockerfile`, rebuild once:
  `docker compose up -d --build`.
- The `ui` service has no image of its own; it runs `pnpm install` when it starts, so after
  adding frontend dependencies run `docker compose restart ui` (no rebuild needed).

## Production

Use `compose.prod.yaml` directly. It is a complete production stack and pulls the published image.
Production serves static assets from the image with WhiteNoise (no `static_files` volume mount in prod).
The app container runs migrations automatically at startup, then serves with
gunicorn (3 workers × 4 threads by default, see `GUNICORN_WORKERS`/`GUNICORN_THREADS`).

```bash
docker compose -f compose.prod.yaml up -d
```

## Notes

- This project is primarily tailored for personal self-hosted usage.
- Keep secrets in `.env` only; do not commit real credentials.
- Redis defaults are split: `REDIS_URL` uses DB `0` (cache) and Celery uses DB `1` (`CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`).
- WeTrakr API imports are optional: set `WETRAKR_CLIENT_ID` (and `WETRAKR_CLIENT_SECRET` if the app has one), and register `WETRAKR_REDIRECT_URI` (`https://<your-host>/api/tracking/wetrakr/callback/`) as a redirect URI of your WeTrakr app. See `docs/import-pipeline.md`.
- Contribution and security expectations are in `CONTRIBUTING.md` and `SECURITY.md`.
