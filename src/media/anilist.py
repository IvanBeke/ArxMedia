"""AniList GraphQL client and the local catalog rows built from it."""

import html
import logging
import re
import time
from datetime import date

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.translation import gettext as _

from .http import build_session, response_cache_key
from .models import AniListMedia, AniListMediaType

logger = logging.getLogger(__name__)

SEARCH_PAGE_SIZE = 20
BATCH_SIZE = 50
SEARCH_CACHE_TTL = 60 * 60
DETAIL_CACHE_TTL = 24 * 60 * 60
MAX_ATTEMPTS = 3
MAX_RETRY_WAIT_SECONDS = 65
LOW_REMAINING = 2
LOW_REMAINING_PAUSE_SECONDS = 5

MEDIA_FIELDS = """
  id idMal type format isAdult status(version: 2)
  title { romaji english }
  description(asHtml: false)
  coverImage { extraLarge large }
  bannerImage
  startDate { year month day }
  endDate { year month day }
  season seasonYear episodes duration chapters volumes genres meanScore
"""

_CARD_FIELDS = """
  id idMal type format isAdult
  title { romaji english }
  coverImage { large }
  meanScore seasonYear startDate { year }
"""

SEARCH_QUERY = f"""
query ($search: String, $type: MediaType, $page: Int, $perPage: Int, $isAdult: Boolean) {{
  Page(page: $page, perPage: $perPage) {{
    pageInfo {{ hasNextPage }}
    media(search: $search, type: $type, isAdult: $isAdult, sort: SEARCH_MATCH) {{ {MEDIA_FIELDS} }}
  }}
}}
"""

_PERSON_FIELDS = 'id name { full } image { large } siteUrl'

DETAIL_QUERY = f"""
query ($id: Int) {{
  Media(id: $id) {{
    {MEDIA_FIELDS}
    nativeTitle: title {{ native }}
    popularity source(version: 3)
    studios(isMain: true) {{ nodes {{ name }} }}
    characters(sort: [ROLE, RELEVANCE, ID], perPage: 25) {{
      edges {{ role node {{ {_PERSON_FIELDS} }} voiceActors(language: JAPANESE, sort: [RELEVANCE, ID]) {{ name {{ full }} }} }}
    }}
    staff(sort: [RELEVANCE, ID], perPage: 25) {{ edges {{ role node {{ {_PERSON_FIELDS} }} }} }}
    relations {{ edges {{ relationType(version: 2) node {{ {_CARD_FIELDS} }} }} }}
    recommendations(sort: RATING_DESC, perPage: 12) {{ nodes {{ mediaRecommendation {{ {_CARD_FIELDS} }} }} }}
  }}
}}
"""

MEDIA_QUERY = f"""
query ($id: Int) {{
  Media(id: $id) {{ {MEDIA_FIELDS} }}
}}
"""

MANY_QUERY = f"""
query ($ids: [Int], $page: Int, $perPage: Int) {{
  Page(page: $page, perPage: $perPage) {{
    pageInfo {{ hasNextPage }}
    media(id_in: $ids) {{ {MEDIA_FIELDS} }}
  }}
}}
"""

MAL_QUERY = f"""
query ($ids: [Int], $type: MediaType, $page: Int, $perPage: Int) {{
  Page(page: $page, perPage: $perPage) {{
    pageInfo {{ hasNextPage }}
    media(idMal_in: $ids, type: $type) {{ {MEDIA_FIELDS} }}
  }}
}}
"""


class AniListError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class AniListAuthError(AniListError):
    """The token or authorization code was rejected; the user has to connect again."""


class AniListNotFoundError(AniListError):
    pass


class AniListRateLimitError(AniListError):
    pass


def fuzzy_date(value) -> date | None:
    """An AniList FuzzyDate; it needs a year, a missing month or day becomes 1."""
    if not isinstance(value, dict) or not value.get('year'):
        return None
    try:
        return date(value['year'], value.get('month') or 1, value.get('day') or 1)
    except (TypeError, ValueError):
        return None


def clean_description(value) -> str:
    text = re.sub(r'<br\s*/?>\n?', '\n', value or '', flags=re.IGNORECASE)
    text = html.unescape(strip_tags(text))
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def media_fields(node: dict) -> dict:
    """The JSON-safe catalog fields of one AniList media node."""
    title = node.get('title') or {}
    cover = node.get('coverImage') or {}
    start, end = fuzzy_date(node.get('startDate')), fuzzy_date(node.get('endDate'))
    return {
        'anilist_id': node['id'],
        'mal_id': node.get('idMal'),
        'media_type': str(node.get('type') or '').lower(),
        'format': node.get('format') or '',
        'status': node.get('status') or '',
        'title_romaji': (title.get('romaji') or '')[:500],
        'title_english': (title.get('english') or '')[:500],
        'description': clean_description(node.get('description')),
        'cover_url': cover.get('extraLarge') or cover.get('large') or '',
        'banner_url': node.get('bannerImage') or '',
        'start_date': start.isoformat() if start else None,
        'end_date': end.isoformat() if end else None,
        'season': node.get('season') or '',
        'season_year': node.get('seasonYear'),
        'episodes': node.get('episodes'),
        'duration': node.get('duration'),
        'chapters': node.get('chapters'),
        'volumes': node.get('volumes'),
        'genres': node.get('genres') or [],
        'mean_score': node.get('meanScore'),
        'is_adult': bool(node.get('isAdult')),
    }


def show_adult() -> bool:
    return getattr(settings, 'ANILIST_SHOW_ADULT', False)


def store_media(fields: dict) -> AniListMedia:
    defaults = {key: value for key, value in fields.items() if key != 'anilist_id'}
    for key in ('start_date', 'end_date'):
        defaults[key] = date.fromisoformat(defaults[key]) if defaults[key] else None
    media, _created = AniListMedia.objects.update_or_create(
        anilist_id=fields['anilist_id'], defaults={**defaults, 'synced_at': timezone.now()}
    )
    return media


def _card(node) -> dict | None:
    if not isinstance(node, dict) or str(node.get('type') or '').lower() not in AniListMediaType.values:
        return None
    title = node.get('title') or {}
    main = title.get('romaji') or title.get('english') or ''
    english = title.get('english') or ''
    return {
        'anilist_id': node['id'],
        'media_type': node['type'].lower(),
        'format': node.get('format') or '',
        'title': main,
        'subtitle': english if english != main else '',
        'cover_url': (node.get('coverImage') or {}).get('large') or '',
        'year': node.get('seasonYear') or (node.get('startDate') or {}).get('year'),
        'mean_score': node.get('meanScore'),
        'is_adult': bool(node.get('isAdult')),
    }


def _person(edge: dict) -> dict | None:
    node = edge.get('node')
    if not node:
        return None
    return {
        'id': node['id'],
        'name': (node.get('name') or {}).get('full') or '',
        'image_url': (node.get('image') or {}).get('large') or '',
        'url': node.get('siteUrl') or '',
        'role': edge.get('role') or '',
    }


def _people(node: dict, key: str) -> list[tuple[dict, dict]]:
    edges = (node.get(key) or {}).get('edges') or []
    return [(edge, person) for edge in edges if (person := _person(edge))]


def _detail_extras(node: dict) -> dict:
    characters = [
        {**person, 'voice_actor': next((actor['name']['full'] for actor in edge.get('voiceActors') or []), '')}
        for edge, person in _people(node, 'characters')
    ]
    return {
        'characters': characters,
        'staff': [person for _edge, person in _people(node, 'staff')],
        'studios': [studio['name'] for studio in (node.get('studios') or {}).get('nodes') or []],
        'source': node.get('source') or '',
        'native_title': (node.get('nativeTitle') or {}).get('native') or '',
        'popularity': node.get('popularity'),
    }


def visible_cards(cards: list[dict]) -> list[dict]:
    """Drop adult titles unless the instance allows them."""
    allowed = show_adult()
    return [
        {key: value for key, value in card.items() if key != 'is_adult'}
        for card in cards
        if allowed or not card['is_adult']
    ]


def _error_message(body, status_code: int) -> str:
    errors = body.get('errors') if isinstance(body, dict) else None
    if isinstance(errors, list) and errors and isinstance(errors[0], dict):
        return str(errors[0].get('message') or '')
    return _('AniList API answered HTTP %(status)s.') % {'status': status_code}


def _raise_for_body(response: requests.Response, body) -> None:
    status_code = response.status_code
    if status_code < 400 and not body.get('errors'):
        return
    message = _error_message(body, status_code)
    if status_code == 401 or 'invalid token' in message.lower():
        raise AniListAuthError(message, status_code=status_code)
    if status_code == 404:
        raise AniListNotFoundError(message, status_code=status_code)
    raise AniListError(message, status_code=status_code)


def _header_number(response: requests.Response, name: str) -> int | None:
    try:
        return int(response.headers[name])
    except (KeyError, TypeError, ValueError):
        return None


def _pause_when_low(response: requests.Response) -> None:
    remaining = _header_number(response, 'X-RateLimit-Remaining')
    if remaining is not None and remaining <= LOW_REMAINING:
        time.sleep(LOW_REMAINING_PAUSE_SECONDS)


def _wait_retry_after(response: requests.Response) -> None:
    retry_after = _header_number(response, 'Retry-After')
    time.sleep(min(retry_after or MAX_RETRY_WAIT_SECONDS, MAX_RETRY_WAIT_SECONDS))


class AniListService:
    def __init__(self):
        self._session = build_session()

    def graphql(self, query: str, variables: dict, *, access_token: str | None = None, wait: bool = False) -> dict:
        """Run one query. Tasks pass `wait=True` to sit out rate limits; web requests never wait."""
        headers = {'Accept': 'application/json'}
        if access_token:
            headers['Authorization'] = f'Bearer {access_token}'
        response = self._post(query, variables, headers, wait)
        try:
            body = response.json()
        except ValueError as exc:
            raise AniListError(_('AniList returned an unreadable response.'), status_code=response.status_code) from exc
        if not isinstance(body, dict):
            raise AniListError(_('AniList returned an unreadable response.'), status_code=response.status_code)
        _raise_for_body(response, body)
        return body.get('data') or {}

    def _post(self, query, variables, headers, wait: bool) -> requests.Response:
        attempts = MAX_ATTEMPTS if wait else 1
        for attempt in range(1, attempts + 1):
            response = self._send(query, variables, headers)
            if response.status_code != 429:
                if wait:
                    _pause_when_low(response)
                return response
            if attempt < attempts:
                _wait_retry_after(response)
        raise AniListRateLimitError(
            _('AniList is rate limiting requests. Try again in a minute.'), status_code=429
        )

    def _send(self, query, variables, headers) -> requests.Response:
        try:
            return self._session.post(
                getattr(settings, 'ANILIST_API_URL', ''),
                json={'query': query, 'variables': variables},
                headers=headers,
                timeout=getattr(settings, 'ANILIST_API_TIMEOUT', 30.0),
            )
        except requests.RequestException as exc:
            raise AniListError(_('Could not reach AniList: %(error)s') % {'error': exc}) from exc

    def search(self, query: str, media_type: str, page: int = 1) -> dict:
        variables = {'search': query, 'type': media_type.upper(), 'page': page, 'perPage': SEARCH_PAGE_SIZE}
        if not getattr(settings, 'ANILIST_SHOW_ADULT', False):
            variables['isAdult'] = False
        cache_key = response_cache_key('anilist', 'search', variables)
        if (cached := cache.get(cache_key)) is not None:
            return cached
        page_data = self.graphql(SEARCH_QUERY, variables).get('Page') or {}
        result = {
            'results': [media_fields(node) for node in page_data.get('media') or []],
            'has_next': bool((page_data.get('pageInfo') or {}).get('hasNextPage')),
        }
        cache.set(cache_key, result, SEARCH_CACHE_TTL)
        return result

    def media_detail(self, anilist_id: int, *, use_cache: bool = True) -> dict:
        """Catalog fields plus relations, recommendations and credits, which are only cached, never stored."""
        cache_key = response_cache_key('anilist', 'detail-v5', {'id': anilist_id})
        if use_cache and (cached := cache.get(cache_key)) is not None:
            return cached
        node = self.graphql(DETAIL_QUERY, {'id': anilist_id}).get('Media')
        if not node:
            raise AniListNotFoundError(_('AniList does not have this title.'), status_code=404)
        relations = [
            {**card, 'relation_type': edge.get('relationType') or ''}
            for edge in (node.get('relations') or {}).get('edges') or []
            if (card := _card(edge.get('node')))
        ]
        recommendations = [
            _card(row.get('mediaRecommendation')) for row in (node.get('recommendations') or {}).get('nodes') or []
        ]
        result = {
            'media': media_fields(node),
            'extras': _detail_extras(node),
            'relations': relations,
            'recommendations': [card for card in recommendations if card],
        }
        cache.set(cache_key, result, DETAIL_CACHE_TTL)
        return result

    def sync_media(self, anilist_id: int, *, wait: bool = False) -> AniListMedia:
        node = self.graphql(MEDIA_QUERY, {'id': anilist_id}, wait=wait).get('Media')
        if not node:
            raise AniListNotFoundError(_('AniList does not have this title.'), status_code=404)
        return store_media(media_fields(node))

    def _walk_media(self, query: str, variables: dict, wait: bool):
        page = 1
        while True:
            data = self.graphql(query, {**variables, 'page': page, 'perPage': BATCH_SIZE}, wait=wait).get('Page') or {}
            yield from data.get('media') or []
            if not (data.get('pageInfo') or {}).get('hasNextPage'):
                return
            page += 1

    def sync_many(self, anilist_ids: list[int], *, wait: bool = True) -> int:
        stored = 0
        for start in range(0, len(anilist_ids), BATCH_SIZE):
            for node in self._walk_media(MANY_QUERY, {'ids': anilist_ids[start:start + BATCH_SIZE]}, wait):
                store_media(media_fields(node))
                stored += 1
        return stored

    def resolve_mal_ids(self, media_type: str, mal_ids: list[int], *, wait: bool = True) -> dict[int, list[int]]:
        """Map MAL ids to AniList ids, storing every title found."""
        found: dict[int, list[int]] = {}
        for start in range(0, len(mal_ids), BATCH_SIZE):
            variables = {'ids': mal_ids[start:start + BATCH_SIZE], 'type': media_type.upper()}
            for node in self._walk_media(MAL_QUERY, variables, wait):
                media = store_media(media_fields(node))
                if media.mal_id:
                    found.setdefault(media.mal_id, []).append(media.anilist_id)
        return found


anilist = AniListService()
