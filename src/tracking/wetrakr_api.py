"""WeTrakr API client: OAuth (Authorization Code + PKCE), the sync reads an import needs and the writes for user actions."""

import base64
import hashlib
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext as _

from .choices import MediaType

logger = logging.getLogger(__name__)

USER_AGENT = 'ArxMedia/1.0 (+https://github.com/arxmedia)'
API_VERSION = '1'
PAGE_SIZE = 5000
MAX_ATTEMPTS = 3
MAX_RETRY_WAIT_SECONDS = 30
REFRESH_TOKEN_LIFETIME = timedelta(days=180)
DAILY_QUOTA_CODES = frozenset({'QUOTA_EXCEEDED', 'APP_QUOTA_EXCEEDED', 'APP_USER_QUOTA_EXCEEDED'})
RETRY_STATUSES = frozenset({429, 502, 503, 504})

TRACKING = 'tracking'
RATINGS = 'ratings'
FAVORITES = 'favorites'
LISTS = 'lists'
SYNC_GROUPS = (TRACKING, RATINGS, FAVORITES, LISTS)

# Movie lists WeTrakr also has (watched, playing) are covered by the play history.
TRACKING_LISTS: dict[str, tuple[str, ...]] = {
    'movies': ('planning', 'dropped'),
    'shows': ('planning', 'watching', 'waiting', 'hold', 'dropped', 'watched'),
}


class WetrakrError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None, code: str = ''):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class WetrakrAuthError(WetrakrError):
    """The token or authorization code was rejected; the user has to connect again."""


class WetrakrLockedListError(WetrakrError):
    """The list is locked by the owner's plan quota (HTTP 420)."""


@dataclass(frozen=True)
class TokenSet:
    access_token: str
    refresh_token: str
    access_expires_at: datetime
    refresh_expires_at: datetime


def _api_url() -> str:
    return getattr(settings, 'WETRAKR_API_URL', '')


def is_configured() -> bool:
    return bool(getattr(settings, 'WETRAKR_CLIENT_ID', ''))


def _headers(access_token: str | None = None) -> dict[str, str]:
    headers = {
        'wetrakr-api-key': getattr(settings, 'WETRAKR_CLIENT_ID', ''),
        'wetrakr-api-version': API_VERSION,
        'User-Agent': USER_AGENT,
        'Accept': 'application/json',
    }
    if access_token:
        headers['Authorization'] = f'Bearer {access_token}'
    return headers


def _error_fields(response: requests.Response) -> tuple[str, str]:
    """Return (code, message) from a WeTrakr error body, which comes in two shapes."""
    try:
        body = response.json()
    except ValueError:
        return '', ''
    if not isinstance(body, dict):
        return '', ''
    error = body.get('error')
    if isinstance(error, dict):
        return str(error.get('code') or ''), str(error.get('message') or '')
    return (error if isinstance(error, str) else ''), str(body.get('message') or '')


def _raise_for_status(response: requests.Response) -> None:
    status = response.status_code
    if status < 400:
        return
    code, message = _error_fields(response)
    message = message or _('WeTrakr API answered HTTP %(status)s.') % {'status': status}
    if status == 401:
        raise WetrakrAuthError(message, status_code=status, code=code)
    if status == 420:
        raise WetrakrLockedListError(message, status_code=status, code=code)
    raise WetrakrError(message, status_code=status, code=code)


def _retry_wait(response: requests.Response | None, attempt: int) -> float:
    header = response.headers.get('Retry-After') if response is not None else None
    try:
        wait = float(header) if header else float(2 ** attempt)
    except ValueError:
        wait = float(2 ** attempt)
    return min(wait, MAX_RETRY_WAIT_SECONDS)


def _is_retryable(response: requests.Response) -> bool:
    return response.status_code in RETRY_STATUSES and _error_fields(response)[0] not in DAILY_QUOTA_CODES


def _request_once(session, method, url, access_token, params, body, *, final: bool):
    """One HTTP attempt; a network error returns None unless it was the final attempt."""
    try:
        return session.request(
            method,
            url,
            headers=_headers(access_token),
            params=params,
            json=body,
            timeout=getattr(settings, 'WETRAKR_API_TIMEOUT', 30.0),
        )
    except requests.RequestException as exc:
        if final:
            raise WetrakrError(_('Could not reach WeTrakr: %(error)s') % {'error': exc}) from exc
        return None


def _send(session: requests.Session, method: str, path: str, *, access_token=None, params=None, body=None):
    """One logical request with bounded retries on rate limiting, 5xx and network errors."""
    url = f'{_api_url()}{path}'
    response = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        response = _request_once(session, method, url, access_token, params, body, final=attempt == MAX_ATTEMPTS)
        if response is not None and not _is_retryable(response):
            break
        if attempt < MAX_ATTEMPTS:
            time.sleep(_retry_wait(response, attempt))
    assert response is not None
    _raise_for_status(response)
    return response


def _json(response: requests.Response):
    try:
        return response.json()
    except ValueError as exc:
        raise WetrakrError(_('WeTrakr returned an unreadable response.'), status_code=response.status_code) from exc


def _token_set(payload: dict, *, fallback_refresh_token: str = '') -> TokenSet:
    access_token = payload.get('access_token')
    refresh_token = payload.get('refresh_token') or payload.get('new_refresh_token') or fallback_refresh_token
    if not access_token or not refresh_token:
        raise WetrakrAuthError(_('WeTrakr did not return usable tokens.'))
    now = timezone.now()
    try:
        lifetime = timedelta(seconds=int(payload.get('expires_in') or 0))
    except (TypeError, ValueError):
        lifetime = timedelta(0)
    return TokenSet(
        access_token=access_token,
        refresh_token=refresh_token,
        access_expires_at=now + (lifetime or timedelta(days=7)),
        refresh_expires_at=now + REFRESH_TOKEN_LIFETIME,
    )


def new_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(32)
    digest = hashlib.sha256(verifier.encode('ascii')).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')


def build_authorize_url(redirect_uri: str, state: str, code_challenge: str) -> str:
    query = urlencode(
        {
            'client_id': getattr(settings, 'WETRAKR_CLIENT_ID', ''),
            'redirect_uri': redirect_uri,
            'code_challenge': code_challenge,
            'code_challenge_method': 'S256',
            'state': state,
        }
    )
    return f'{_api_url()}/oauth/authorize?{query}'


def exchange_code(code: str, code_verifier: str) -> TokenSet:
    body = {'client_id': getattr(settings, 'WETRAKR_CLIENT_ID', ''), 'code': code, 'code_verifier': code_verifier}
    if client_secret := getattr(settings, 'WETRAKR_CLIENT_SECRET', ''):
        body['client_secret'] = client_secret
    try:
        response = _send(requests.Session(), 'POST', '/oauth/token', body=body)
    except WetrakrError as exc:
        if exc.status_code == 400:
            raise WetrakrAuthError(exc.message, status_code=400, code=exc.code) from exc
        raise
    return _token_set(_json(response))


def refresh_tokens(refresh_token: str) -> TokenSet:
    try:
        response = _send(requests.Session(), 'POST', '/oauth/token/refresh', body={'refresh_token': refresh_token})
    except WetrakrError as exc:
        if exc.status_code in (400, 401):
            raise WetrakrAuthError(exc.message, status_code=exc.status_code, code=exc.code) from exc
        raise
    return _token_set(_json(response), fallback_refresh_token=refresh_token)


def revoke_tokens(access_token: str, refresh_token: str) -> bool:
    """Best effort: a token that is already invalid needs no revoking."""
    try:
        response = _send(
            requests.Session(), 'POST', '/oauth/logout', access_token=access_token, body={'refresh_token': refresh_token}
        )
        return bool(response.json().get('revoked', True))
    except (WetrakrError, ValueError, AttributeError):
        logger.info('Could not revoke the WeTrakr token.')
        return False


def iso_timestamp(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return value.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


def _title_body(media_type: str, tmdb_id: int, **fields) -> dict:
    group = 'movies' if media_type == MediaType.MOVIE else 'shows'
    return {group: [{'ids': {'tmdb': tmdb_id}, **fields}]}


def _date_fields(watched_at) -> dict:
    return {'tracked_at': iso_timestamp(watched_at)} if watched_at else {'tracked_at_unknown': True}


def _plays_body(media_type: str, tmdb_id: int, plays: list[tuple]) -> dict:
    """The request body for one title's (season, episode, extra fields) plays."""
    if media_type == MediaType.MOVIE:
        return _title_body(media_type, tmdb_id, status='watched', **plays[0][2])
    seasons: dict[int, list] = {}
    for season, episode, fields in plays:
        seasons.setdefault(season, []).append({'number': episode, 'status': 'watched', **fields})
    return _title_body(
        media_type, tmdb_id, seasons=[{'number': number, 'episodes': rows} for number, rows in seasons.items()]
    )


def _refused(answer) -> bool:
    """A successful response can still refuse items; adding what is already there is fine."""
    if not isinstance(answer, dict):
        return False
    rows = {
        key: [row for group in (answer.get(key) or {}).values() if isinstance(group, list) for row in group]
        for key in ('notFound', 'errored')
    }
    return bool(rows['notFound']) or any(
        not str(row.get('error', '') if isinstance(row, dict) else row).startswith('Already') for row in rows['errored']
    )


class WetrakrClient:
    """Sync client for one user. Requests run one after another, as the API requires."""

    def __init__(self, access_token: str):
        self.access_token = access_token
        self._session = requests.Session()

    def add_plays(self, media_type: str, tmdb_id: int, plays: list[tuple]) -> None:
        """`plays` holds (season, episode, watched_at); a movie has no season or episode."""
        dated = [(season, episode, _date_fields(watched_at)) for season, episode, watched_at in plays]
        self._write('/sync/tracking', {**_plays_body(media_type, tmdb_id, dated), 'allow_rewatch': False})

    def remove_plays(self, media_type: str, tmdb_id: int, plays: list[tuple]) -> None:
        bare: list[tuple] = [(season, episode, {}) for season, episode, _watched_at in plays]
        self._write('/sync/tracking/remove', _plays_body(media_type, tmdb_id, bare), check=False)

    def move_play(self, media_type: str, tmdb_id: int, season, episode, old, new) -> None:
        if old and new:
            dates = {'tracked_at': iso_timestamp(old), 'updated_tracked_at': iso_timestamp(new)}
            self._write('/sync/tracking/update', _plays_body(media_type, tmdb_id, [(season, episode, dates)]))
            return
        # WeTrakr finds a play to move by its date, so one without a date is replaced.
        self.remove_plays(media_type, tmdb_id, [(season, episode, old)])
        self.add_plays(media_type, tmdb_id, [(season, episode, new)])

    def set_dropped(self, media_type: str, tmdb_id: int) -> None:
        self._write('/sync/tracking', _title_body(media_type, tmdb_id, status='dropped'))

    def remove_dropped(self, media_type: str, tmdb_id: int) -> None:
        body = _title_body(media_type, tmdb_id, status='dropped')
        self._write('/sync/tracking/remove', body, check=False)

    def set_rating(self, media_type: str, tmdb_id: int, score: int) -> None:
        self._write('/sync/ratings', _title_body(media_type, tmdb_id, rating=score))

    def _write(self, path: str, body: dict, *, check: bool = True) -> None:
        answer = _json(_send(self._session, 'POST', path, access_token=self.access_token, body=body))
        if check and _refused(answer):
            raise WetrakrError(_('WeTrakr refused the change: %(answer)s') % {'answer': answer})

    def _get(self, path: str, params: dict | None = None) -> requests.Response:
        return _send(self._session, 'GET', path, access_token=self.access_token, params=params)

    def _walk(self, path: str, params: dict | None = None) -> list[dict]:
        """Collect every row of a paginated endpoint, by cursor (compact) or by page number."""
        query = {'compact': 'true', 'limit': PAGE_SIZE, **(params or {})}
        rows: list[dict] = []
        while True:
            response = self._get(path, query)
            payload = _json(response)
            if isinstance(payload, list):
                rows.extend(row for row in payload if isinstance(row, dict))
            cursor = response.headers.get('X-Pagination-Next')
            if cursor:
                query['after'] = cursor
                continue
            page = _header_int(response, 'X-Pagination-Page')
            page_count = _header_int(response, 'X-Pagination-Page-Count')
            if page and page_count and page < page_count:
                query.pop('after', None)
                query['page'] = page + 1
                continue
            return rows

    def last_activities(self) -> dict:
        payload = _json(self._get('/sync/last_activities'))
        return payload if isinstance(payload, dict) else {}

    def plays(self, target: str, from_date) -> list[dict]:
        return self._walk(f'/sync/tracking/watched/history/{target}', _from_date_param(from_date))

    def tracking_list(self, status: str, target: str, from_date) -> list[dict]:
        return self._walk(f'/sync/tracking/{status}/{target}', _from_date_param(from_date))

    def ratings(self, target: str, from_date) -> list[dict]:
        return self._walk(f'/sync/ratings/{target}', _from_date_param(from_date))

    def favorites(self, target: str, from_date) -> list[dict]:
        return self._walk(f'/sync/favorites/{target}', _from_date_param(from_date))

    def lists(self, from_date) -> list[dict]:
        payload = _json(self._get('/sync/lists', _from_date_param(from_date)))
        return [row for row in payload if isinstance(row, dict)] if isinstance(payload, list) else []

    def list_items(self, list_id: int) -> list[dict]:
        return self._walk(f'/sync/lists/{list_id}/items')


def _header_int(response: requests.Response, name: str) -> int:
    try:
        return int(response.headers[name])
    except (KeyError, TypeError, ValueError):
        return 0


def _from_date_param(from_date) -> dict:
    value = iso_timestamp(from_date)
    return {'from_date': value} if value else {}


def _fetch_tracking(client: WetrakrClient, from_date) -> dict:
    plays = [{**row, 'target': target} for target in ('movies', 'episodes') for row in client.plays(target, from_date)]
    statuses = [
        {**row, 'target': target, 'list': status}
        for target, list_names in TRACKING_LISTS.items()
        for status in list_names
        for row in client.tracking_list(status, target, from_date)
    ]
    return {'plays': plays, 'statuses': statuses}


def _fetch_lists(client: WetrakrClient, from_date) -> list[dict]:
    result = []
    for list_row in client.lists(from_date):
        entry = {key: list_row.get(key) for key in ('id', 'name', 'description', 'privacy', 'status', 'locked')}
        list_id = list_row.get('id')
        if isinstance(list_id, int) and entry.get('status') != 'removed' and not entry.get('locked'):
            try:
                entry['items'] = client.list_items(list_id)
            except WetrakrLockedListError:
                entry['locked'] = True
        result.append(entry)
    return result


def fetch_snapshot(client: WetrakrClient, groups: tuple[str, ...] | list[str], from_dates: dict | None = None) -> dict:
    """Read the requested groups into a JSON-serializable snapshot (full when no from_date is given)."""
    from_dates = from_dates or {}
    snapshot: dict = {'version': 1, 'groups': list(groups)}
    if TRACKING in groups:
        snapshot.update(_fetch_tracking(client, from_dates.get(TRACKING)))
    if RATINGS in groups:
        snapshot['ratings'] = [
            row for target in ('movies', 'shows') for row in client.ratings(target, from_dates.get(RATINGS))
        ]
    if FAVORITES in groups:
        snapshot['favorites'] = [
            row for target in ('movies', 'shows') for row in client.favorites(target, from_dates.get(FAVORITES))
        ]
    if LISTS in groups:
        snapshot['lists'] = _fetch_lists(client, from_dates.get(LISTS))
    return snapshot
