from typing import Union

from .emby import EmbyInterface
from .jellyfin import JellyfinInterface
from .magick import ImageMagickInterface
from .plex import PlexInterface
from .sonarr import SonarrInterface
from .tautulli import TautulliInterface
from .tmdb import TMDbInterface
from .tvdb import TVDbInterface

type AnyInterface = (
    EmbyInterface
    | JellyfinInterface
    | PlexInterface
    | SonarrInterface
    | TMDbInterface
    | TVDbInterface
)

type EpisodeDataSourceInterface = (
    EmbyInterface
    | JellyfinInterface
    | PlexInterface
    | SonarrInterface
    | TMDbInterface
)

type MediaServerInterface = (
    EmbyInterface
    | JellyfinInterface
    | PlexInterface
)

__all__ = [
    'AnyInterface',
    'EmbyInterface',
    'EpisodeDataSourceInterface',
    'ImageMagickInterface',
    'JellyfinInterface',
    'MediaServerInterface',
    'PlexInterface',
    'SonarrInterface',
    'TMDbInterface',
    'TVDbInterface',
    'TautulliInterface',
]
