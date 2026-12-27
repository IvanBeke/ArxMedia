"""Search and detail endpoints for the AniList catalog."""

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import APIException, NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from tracking.import_errors import AniListErrorCode
from tracking.models import AnimeMangaEntry
from tracking.serializers import AnimeMangaEntrySerializer

from .anilist import (
    AniListError,
    AniListNotFoundError,
    AniListRateLimitError,
    anilist,
    show_adult,
    store_media,
    visible_cards,
)
from .models import AniListMedia, AniListMediaType
from .serializers import AniListMediaSerializer
from .views import MetadataRefreshThrottle

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(hours=24)


class AniListUnavailable(APIException):
    def __init__(self, exc: AniListError):
        if isinstance(exc, AniListNotFoundError):
            super().__init__(detail={'detail': _('Resource not found.')})
            self.status_code = status.HTTP_404_NOT_FOUND
        elif isinstance(exc, AniListRateLimitError):
            message = _('AniList is rate limiting requests. Try again in a minute.')
            super().__init__(detail={'error_code': AniListErrorCode.ANILIST_RATE_LIMITED, 'detail': message})
            self.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        else:
            super().__init__(detail={'detail': _('AniList is unavailable right now.')})
            self.status_code = status.HTTP_502_BAD_GATEWAY


def _page_number(request) -> int:
    try:
        page = int(request.query_params.get('page', 1))
    except (TypeError, ValueError):
        page = 0
    if page < 1:
        raise ValidationError({'page': _('%(key)s must be an integer.') % {'key': 'page'}})
    return page


def _with_entries(user, cards: list[dict]) -> list[dict]:
    """Add the user's status and score to each card."""
    entries = {
        anilist_id: (entry_status, score)
        for anilist_id, entry_status, score in AnimeMangaEntry.objects.filter(
            user=user, media__anilist_id__in=[card['anilist_id'] for card in cards]
        ).values_list('media__anilist_id', 'status', 'score')
    }
    return [
        {**card, **dict(zip(('user_status', 'user_score'), entries.get(card['anilist_id'], (None, None)), strict=True))}
        for card in cards
    ]


def _search_result(fields: dict) -> dict:
    media = AniListMedia(**{key: fields[key] for key in ('media_type', 'title_romaji', 'title_english', 'season_year')})
    start_year = int(fields['start_date'][:4]) if fields['start_date'] else None
    return {
        **{key: fields[key] for key in ('anilist_id', 'media_type', 'format', 'cover_url', 'mean_score')},
        'title': media.title,
        'subtitle': media.subtitle,
        'year': fields['season_year'] or start_year,
        'count': fields['episodes'] if fields['media_type'] == AniListMediaType.ANIME else fields['chapters'],
    }


@transaction.non_atomic_requests
@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def anilist_search(request):
    query = request.query_params.get('q', '').strip()
    media_type = request.query_params.get('type', AniListMediaType.ANIME)
    if media_type not in AniListMediaType.values:
        options = ', '.join(AniListMediaType.values)
        raise ValidationError({'type': _('Must be one of: %(options)s.') % {'options': options}})
    page = _page_number(request)
    if not query:
        return Response({'results': [], 'page': page, 'has_next': False})
    try:
        data = anilist.search(query, media_type, page)
    except AniListError as exc:
        logger.warning('AniList search failed: %s', exc)
        raise AniListUnavailable(exc) from exc
    results = _with_entries(request.user, [_search_result(row) for row in data['results']])
    return Response({'results': results, 'page': page, 'has_next': data['has_next']})


EMPTY_EXTRAS: dict = {'characters': [], 'staff': [], 'studios': [], 'source': '', 'native_title': '', 'popularity': None}


def _detail_payload(request, media: AniListMedia, detail: dict) -> dict:
    if media.is_adult and not show_adult():
        raise NotFound()
    entry = AnimeMangaEntry.objects.filter(user=request.user, media=media).select_related('media').first()
    return {
        **AniListMediaSerializer(media).data,
        **EMPTY_EXTRAS,
        **detail.get('extras', {}),
        'relations': _with_entries(request.user, visible_cards(detail.get('relations', []))),
        'recommendations': _with_entries(request.user, visible_cards(detail.get('recommendations', []))),
        'entry': AnimeMangaEntrySerializer(entry).data if entry else None,
    }


@transaction.non_atomic_requests
@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def anilist_detail(request, anilist_id):
    media = AniListMedia.objects.filter(anilist_id=anilist_id).first()
    detail: dict = {}
    try:
        detail = anilist.media_detail(anilist_id)
        if media is None or timezone.now() - media.synced_at > STALE_AFTER:
            media = store_media(detail['media'])
    except AniListError as exc:
        logger.warning('AniList detail failed for %s: %s', anilist_id, exc)
        if media is None:
            raise AniListUnavailable(exc) from exc
    return Response(_detail_payload(request, media, detail))


@transaction.non_atomic_requests
@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
@throttle_classes([UserRateThrottle, MetadataRefreshThrottle])
def anilist_refresh(request, anilist_id):
    try:
        detail = anilist.media_detail(anilist_id, use_cache=False)
    except AniListError as exc:
        logger.warning('AniList refresh failed for %s: %s', anilist_id, exc)
        raise AniListUnavailable(exc) from exc
    return Response(_detail_payload(request, store_media(detail['media']), detail))
