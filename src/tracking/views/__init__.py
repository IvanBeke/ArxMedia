"""Tracking API views, grouped by feature."""

from .anilist import (
    AniListAuthorizeView,
    AniListCallbackView,
    AniListConfirmView,
    AniListConnectionView,
    AniListSettingsView,
    AniListStatusView,
    AniListSyncView,
)
from .anime_manga import anime_manga_entry, anime_manga_list
from .episodes import (
    mark_episode_watched,
    mark_season_watched,
    mark_show_watched,
    unmark_episode_watched,
    unmark_season_watched,
    unmark_show_watched,
    watched_episodes,
)
from .history import (
    RatingListCreateView,
    ReviewListCreateView,
    WatchEntryDetailView,
    WatchEntryListCreateView,
    recent_activity,
)
from .library import (
    my_movies_list,
    my_shows_list,
    up_next,
    upcoming,
)
from .lists import (
    CustomListDetailView,
    CustomListListCreateView,
    ListItemDetailView,
    ListItemListCreateView,
    ListItemReorderView,
)
from .recommendations import recommendations
from .transfer import (
    DataExportView,
    DataImportView,
    DataJobCancelView,
    DataJobConfirmView,
    DataJobFileView,
    DataJobListView,
    DataJobStatusView,
)
from .watchlist import (
    WatchlistDetailView,
    WatchlistListCreateView,
    drop_media,
)
from .wetrakr import (
    WetrakrAuthorizeView,
    WetrakrCallbackView,
    WetrakrConfirmView,
    WetrakrConnectionView,
    WetrakrSettingsView,
    WetrakrStatusView,
    WetrakrSyncView,
)

__all__ = [
    'AniListAuthorizeView',
    'AniListCallbackView',
    'AniListConfirmView',
    'AniListConnectionView',
    'AniListSettingsView',
    'AniListStatusView',
    'AniListSyncView',
    'CustomListDetailView',
    'CustomListListCreateView',
    'DataExportView',
    'DataImportView',
    'DataJobCancelView',
    'DataJobConfirmView',
    'DataJobFileView',
    'DataJobListView',
    'DataJobStatusView',
    'ListItemDetailView',
    'ListItemListCreateView',
    'ListItemReorderView',
    'RatingListCreateView',
    'ReviewListCreateView',
    'WatchEntryDetailView',
    'WatchEntryListCreateView',
    'WatchlistDetailView',
    'WatchlistListCreateView',
    'WetrakrAuthorizeView',
    'WetrakrCallbackView',
    'WetrakrConfirmView',
    'WetrakrConnectionView',
    'WetrakrSettingsView',
    'WetrakrStatusView',
    'WetrakrSyncView',
    'anime_manga_entry',
    'anime_manga_list',
    'drop_media',
    'mark_episode_watched',
    'mark_season_watched',
    'mark_show_watched',
    'my_movies_list',
    'my_shows_list',
    'recent_activity',
    'recommendations',
    'unmark_episode_watched',
    'unmark_season_watched',
    'unmark_show_watched',
    'up_next',
    'upcoming',
    'watched_episodes',
]
