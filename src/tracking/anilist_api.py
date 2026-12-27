"""AniList OAuth and the list reads an import needs."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext as _

from media.anilist import MEDIA_FIELDS, AniListAuthError, AniListError, anilist
from media.models import AniListMediaType

CHUNK_SIZE = 500
DEFAULT_TOKEN_LIFETIME = timedelta(days=365)

VIEWER_QUERY = 'query { Viewer { id name } }'

LIST_QUERY = f"""
query ($userId: Int, $type: MediaType, $chunk: Int, $perChunk: Int) {{
  MediaListCollection(
    userId: $userId, type: $type, chunk: $chunk, perChunk: $perChunk, forceSingleCompletedList: true
  ) {{
    hasNextChunk
    lists {{
      entries {{
        mediaId status score(format: POINT_100) progress progressVolumes createdAt updatedAt
        startedAt {{ year month day }}
        completedAt {{ year month day }}
        media {{ {MEDIA_FIELDS} }}
      }}
    }}
  }}
}}
"""


@dataclass(frozen=True)
class TokenSet:
    access_token: str
    refresh_token: str
    access_expires_at: datetime


def is_configured() -> bool:
    return bool(_setting('ANILIST_CLIENT_ID') and _setting('ANILIST_CLIENT_SECRET'))


def _setting(name: str) -> str:
    return getattr(settings, name, '')


def build_authorize_url(redirect_uri: str, state: str) -> str:
    query = urlencode(
        {
            'client_id': _setting('ANILIST_CLIENT_ID'),
            'redirect_uri': redirect_uri,
            'response_type': 'code',
            'state': state,
        }
    )
    return f'{_setting("ANILIST_AUTH_URL")}/authorize?{query}'


def _post_token(body: dict) -> dict:
    body = {
        'client_id': _setting('ANILIST_CLIENT_ID'),
        'client_secret': _setting('ANILIST_CLIENT_SECRET'),
        **body,
    }
    try:
        response = requests.post(
            f'{_setting("ANILIST_AUTH_URL")}/token',
            json=body,
            headers={'Accept': 'application/json'},
            timeout=getattr(settings, 'ANILIST_API_TIMEOUT', 30.0),
        )
    except requests.RequestException as exc:
        raise AniListError(_('Could not reach AniList: %(error)s') % {'error': exc}) from exc
    return _token_payload(response)


def _token_payload(response: requests.Response) -> dict:
    if response.status_code in (400, 401):
        raise AniListAuthError(_('AniList rejected the authorization.'), status_code=response.status_code)
    try:
        payload = response.json() if response.status_code < 400 else None
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        message = _('AniList API answered HTTP %(status)s.') % {'status': response.status_code}
        raise AniListError(message, status_code=response.status_code)
    return payload


def _lifetime(value) -> timedelta:
    try:
        return timedelta(seconds=int(value or 0)) or DEFAULT_TOKEN_LIFETIME
    except (TypeError, ValueError):
        return DEFAULT_TOKEN_LIFETIME


def _request_tokens(body: dict, *, fallback_refresh_token: str = '') -> TokenSet:
    payload = _post_token(body)
    if not payload.get('access_token'):
        raise AniListAuthError(_('AniList did not return usable tokens.'))
    return TokenSet(
        access_token=payload['access_token'],
        refresh_token=payload.get('refresh_token') or fallback_refresh_token,
        access_expires_at=timezone.now() + _lifetime(payload.get('expires_in')),
    )


def exchange_code(code: str, redirect_uri: str) -> TokenSet:
    return _request_tokens({'grant_type': 'authorization_code', 'code': code, 'redirect_uri': redirect_uri})


def refresh_tokens(refresh_token: str) -> TokenSet:
    return _request_tokens(
        {'grant_type': 'refresh_token', 'refresh_token': refresh_token}, fallback_refresh_token=refresh_token
    )


def fetch_viewer(access_token: str, *, wait: bool = False) -> dict:
    viewer = anilist.graphql(VIEWER_QUERY, {}, access_token=access_token, wait=wait).get('Viewer') or {}
    if not viewer.get('id'):
        raise AniListAuthError(_('AniList did not return the signed-in user.'))
    return {'id': viewer['id'], 'name': viewer.get('name') or ''}


def _fetch_entries(access_token: str, user_id: int, media_type: str) -> list[dict]:
    """Every list entry of one type, once each; custom lists repeat entries and hold the hidden ones."""
    entries: dict[int, dict] = {}
    chunk = 1
    while True:
        variables = {'userId': user_id, 'type': media_type.upper(), 'chunk': chunk, 'perChunk': CHUNK_SIZE}
        data = anilist.graphql(LIST_QUERY, variables, access_token=access_token, wait=True)
        collection = data.get('MediaListCollection') or {}
        for group in collection.get('lists') or []:
            for entry in group.get('entries') or []:
                entries[entry['mediaId']] = entry
        if not collection.get('hasNextChunk'):
            return list(entries.values())
        chunk += 1


def fetch_snapshot(access_token: str) -> dict:
    """Read both lists into a JSON-serializable snapshot."""
    viewer = fetch_viewer(access_token, wait=True)
    return {
        'version': 1,
        'viewer': viewer,
        **{
            media_type: _fetch_entries(access_token, viewer['id'], media_type)
            for media_type in AniListMediaType.values
        },
    }
