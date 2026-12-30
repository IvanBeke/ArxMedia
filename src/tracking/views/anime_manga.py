"""Anime and manga lists. Imports own the tracked data; here only the status can be set."""

from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Q, Value
from django.db.models.functions import Coalesce, Lower, NullIf
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from accounts.authentication import authenticated_user
from accounts.privacy import can_view_account_content, get_viewer_relationship
from media.anilist import AniListError, anilist, show_adult
from media.anilist_views import AniListUnavailable
from media.models import AniListMedia, AniListMediaType

from ..choices import AnimeMangaStatus
from ..models import AnimeMangaEntry
from ..serializers import AnimeMangaEntrySerializer, AnimeMangaStatusSerializer
from ._helpers import _parse_multi_param

# Sort key -> (expression, default direction)
_SORTS: dict[str, tuple[Any, str]] = {
    'updated': (F('updated_at'), 'desc'),
    'added': (F('created_at'), 'desc'),
    'title': (Lower(Coalesce(NullIf('media__title_romaji', Value('')), 'media__title_english')), 'asc'),
    'progress': (F('progress'), 'desc'),
    'score': (F('score'), 'desc'),
    'started': (F('started_on'), 'desc'),
    'completed': (F('completed_on'), 'desc'),
    'release_date': (F('media__start_date'), 'desc'),
}


def _list_owner(request):
    username = request.query_params.get('username')
    viewer = authenticated_user(request)
    if not username:
        return viewer
    target = get_object_or_404(get_user_model(), username=username)
    if not can_view_account_content(target.account_visibility, get_viewer_relationship(viewer, target)):
        raise PermissionDenied(_('You do not have permission to view this list.'))
    return target


def _validated_choices(values: list[str], allowed: list[str], field: str) -> list[str]:
    if any(value not in allowed for value in values):
        raise ValidationError({field: _('Must be one of: %(options)s.') % {'options': ', '.join(allowed)}})
    return values


def _ordering(params):
    expression, default_direction = _SORTS.get(params.get('sort'), _SORTS['updated'])
    direction = params.get('direction')
    if direction not in ('asc', 'desc'):
        direction = default_direction
    return expression.asc(nulls_last=True) if direction == 'asc' else expression.desc(nulls_last=True)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def anime_manga_list(request):
    params = request.query_params
    entries = AnimeMangaEntry.objects.filter(user=_list_owner(request)).select_related('media')
    if not show_adult():
        entries = entries.exclude(media__is_adult=True)
    if media_type := params.get('media_type'):
        _validated_choices([media_type], AniListMediaType.values, 'media_type')
        entries = entries.filter(media__media_type=media_type)
    if statuses := _validated_choices(_parse_multi_param(params, 'status'), AnimeMangaStatus.values, 'status'):
        entries = entries.filter(status__in=statuses)
    if search := params.get('search', '').strip():
        entries = entries.filter(
            Q(media__title_romaji__icontains=search) | Q(media__title_english__icontains=search)
        )
    paginator = PageNumberPagination()
    page = paginator.paginate_queryset(entries.order_by(_ordering(params), '-id'), request)
    return paginator.get_paginated_response(AnimeMangaEntrySerializer(page, many=True).data)


def _catalog_media(anilist_id: int) -> AniListMedia:
    media = AniListMedia.objects.filter(anilist_id=anilist_id).first()
    if media is not None:
        return media
    try:
        return anilist.sync_media(anilist_id)
    except AniListError as exc:
        raise AniListUnavailable(exc) from exc


@transaction.non_atomic_requests
@api_view(['PUT', 'DELETE'])
@permission_classes([permissions.IsAuthenticated])
def anime_manga_entry(request, anilist_id):
    user = authenticated_user(request)
    if request.method == 'DELETE':
        deleted, _details = AnimeMangaEntry.objects.filter(user=user, media__anilist_id=anilist_id).delete()
        if not deleted:
            raise NotFound()
        return Response(status=status.HTTP_204_NO_CONTENT)
    serializer = AnimeMangaStatusSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    media = _catalog_media(anilist_id)
    if media.is_adult and not show_adult():
        raise NotFound()
    now = timezone.now()
    defaults = {'status': serializer.validated_data['status'], 'updated_at': now}
    entry, created = AnimeMangaEntry.objects.update_or_create(
        user=user,
        media=media,
        defaults=defaults,
        create_defaults={**defaults, 'created_at': now},
    )
    return Response(
        AnimeMangaEntrySerializer(entry).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
    )
