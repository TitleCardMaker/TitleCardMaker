from pathlib import Path
from typing import Literal, overload

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.templates import get_effective_templates
from app.db.query import get_connection, get_interface
from app.dependencies import get_database, get_imagemagick_interface
from app.interfaces.v2 import (
    EmbyInterface,
    JellyfinInterface,
    PlexInterface,
    SonarrInterface,
    TMDbInterface,
    TVDbInterface,
)
from app.interfaces.web import WebInterface
from app.logging.logger import log
from app.models.episode import Episode
from app.models.series import Library, Series
from app.models.source_image import SourceImage as SourceImageModel
from app.schemas.card import SourceImageSchema
from app.schemas.preferences import Style
from app.settings import settings
from app.utils.tiered_settings import TieredSettings


def download_all_series_logos() -> None:
    """
    Schedule-able function to download all Logos for all monitored
    Series in the Database.
    """

    with next(get_database()) as db:
        # Get all Series
        for series in db.query(Series).filter(Series.status != 'disabled').all():
            # If Series is unmonitored, skip
            if series.status != 'monitored':
                log.trace(f'{series} is not monitored, skipping')
                continue

            try:
                download_series_logo(series)
            except HTTPException:
                log.warning(f'{series} skipping logo selection')
                continue


def resolve_source_settings(
        episode: Episode,
        library: Library | None = None,
    ) -> tuple[Style, Path]:
    """
    Get the Episode style and source file for the given Episode.

    Args:
        episode: Episode being evaluated.

    Returns:
        Tuple of the effective Style and the Path to the source file for
        the given Episode.
    """

    # Get effective Template for this Series and Episode
    series = episode.series
    global_template, series_template, episode_template =get_effective_templates(
        series, episode, library,
    )

    # Resolve styles
    watched_style: Style = TieredSettings.resolve_singular_setting(
        settings.default_watched_style,
        getattr(global_template, 'watched_style', None),
        getattr(series_template, 'watched_style', None),
        series.watched_style,
        getattr(series.extras, 'watched_style', None),
        getattr(episode_template, 'watched_style', None),
        episode.watched_style,
    )
    unwatched_style: Style = TieredSettings.resolve_singular_setting(
        settings.default_unwatched_style,
        getattr(global_template, 'unwatched_style', None),
        getattr(series_template, 'unwatched_style', None),
        series.unwatched_style,
        getattr(series.extras, 'unwatched_style', None),
        getattr(episode_template, 'unwatched_style', None),
        episode.unwatched_style,
    )

    # Styles are the same, Episode watch status does not matter
    if (('art' in watched_style and 'art' in unwatched_style)
        or ('unique' in watched_style and 'unique' in unwatched_style)):
        return watched_style, episode.get_source_file(watched_style)

    # Episode is watched, use watched style
    if (episode.is_completely_watched
        or (library and
            episode.get_watched_status(library['interface_id'], library['name'])
        )):
        return watched_style, episode.get_source_file(watched_style)

    # Watch status is unset or Episode is unwatched, use unwatched style
    return unwatched_style, episode.get_source_file(unwatched_style)


def resolve_all_source_settings(episode: Episode) -> list[tuple[Style, Path]]:
    """
    Get all the style and source files for the given Episode. This
    evaluates source settings for all libraries of the parent Series.

    Args:
        episode: Episode being evaluated.

    Returns:
        List of tuples of the effective Style and the Path to the source
        file for the given Episode.
    """

    if episode.series.libraries:
        return [
            resolve_source_settings(episode, library)
            for library in episode.series.libraries
        ]

    return [resolve_source_settings(episode)]


def process_svg_logo(
        url: str,
        series: Series,
        logo_file: Path,
    ) -> str:
    """
    Process the given SVG logo URL, converting it to a PNG file and
    downloading it.

    Args:
        url: URL to the SVG file to download and process.
        series: Series whose logo this is (for logging).
        logo_file: Path to the directory where the logo will be written.

    Returns:
        String of the asset path for the processed logo.

    Raises:
        HTTPException (409): SVG image was returned but cannot be
            converted into PNG.
        HTTPException (400): The logo cannot be downloaded.
    """

    # Download to temporary location pre-conversion
    imagemagick_interface = get_imagemagick_interface()
    success = WebInterface.download_image(
        url, imagemagick_interface.TEMPORARY_SVG_FILE,
    )

    # Downloaded, convert svg -> png
    if success:
        converted_logo = imagemagick_interface.convert_svg_to_png(
            imagemagick_interface.TEMPORARY_SVG_FILE, logo_file,
        )
        # Logo conversion failed, raise 400
        if converted_logo is None:
            raise HTTPException(
                status_code=400,
                detail='SVG logo conversion failed'
            )

        log.debug(f'{series} Converted SVG logo to PNG')
        return f'/source/{series.path_safe_name}/{logo_file.name}'

    # Download failed, raise 400
    raise HTTPException(
        status_code=400,
        detail='Unable to download logo'
    )


def download_series_logo(series: Series,) -> str | None:
    """
    Download the logo for the given Series.

    Args:
        series: Series whose logo to download.

    Returns:
        The URI to the Series logo. None if one cannot be downloaded.

    Raises:
        HTTPException (409): An SVG image was returned but cannot be
            converted into PNG.
        HTTPException (400): The logo cannot be downloaded.
    """

    # Get the Series logo, return if already exists
    if (logo_file := series.get_logo_file()).exists():
        return f'/source/{series.path_safe_name}/logo.png'

    # Resolve image source priority
    image_source_priority = TieredSettings.resolve_singular_setting(
        settings.image_source_priority,
        series.image_source_priority,
    ) or []

    # Go through all image sources
    logo = None
    for interface_id in image_source_priority:
        # Skip if there is no interface for this ID
        if not (interface := get_interface(interface_id, raise_exc=False)):
            log.trace(f'Skipping Interface[{interface_id}] - not found')
            continue

        # Skip interfaces which cannot provide logos
        if isinstance(interface, (PlexInterface, SonarrInterface)):
            log.trace(
                f'{interface.INTERFACE_TYPE}[{interface_id}] cannot provide '
                f'logos'
            )
            continue

        # Handle TMDb and TVDb separately
        if isinstance(interface, (TMDbInterface, TVDbInterface)):
            logo = interface.get_series_logo(series.as_series_info)
        else:
            # Go through each library of this interface
            for _, library in series.get_libraries(interface_id):
                # Stop when a logo has been found
                if logo:
                    break

                try:
                    logo = interface.get_series_logo(
                        library, series.as_series_info
                    )
                except Exception:  # noqa: BLE001
                    log.exception('Error downloading logo')
                    continue

        # If no logo was returned, move on to next image source
        if logo is None:
            log.trace(
                f'{interface.INTERFACE_TYPE}[{interface_id}] did not return a '
                f'logo'
            )
            continue

        # If logo is an svg, convert
        if isinstance(logo, str) and logo.endswith('.svg'):
            return process_svg_logo(logo, series, logo_file)

        # Logo is png and valid, download
        if WebInterface.download_image(logo, logo_file):
            log.info(
                f'{series} Downloaded logo from {interface.INTERFACE_TYPE}'
                f'[{interface_id}]'
            )
            return f'/source/{series.path_safe_name}/{logo_file.name}'

        # Download failed, raise 400
        raise HTTPException(
            status_code=400,
            detail='Unable to download logo'
        )

    # No logo returned
    return None


@overload
def download_episode_source_image(
        db: Session,
        episode: Episode,
        library: Library | None = None,
        *,
        raise_exc: Literal[True],
    ) -> str:
    ...

@overload
def download_episode_source_image(
        db: Session,
        episode: Episode,
        library: Library | None = None,
        *,
        raise_exc: bool = False,
    ) -> str | None:
    ...

def download_episode_source_image(
        db: Session,
        episode: Episode,
        library: Library | None = None,
        *,
        raise_exc: bool = False,
    ) -> str | None:
    """
    Download the source image for the given Episode.

    Args:
        db: Database to update.
        episode: Episode whose source image is being downloaded.
        library: Library associated with this Episode - used for source
            setting and Template evaluation(s).
        raise_exc: Whether to raise any HTTPExceptions.

    Returns:
        URI to the Episode source image. None if no Source Image was
        found.

    Raises:
        HTTPException (400): The image cannot be downloaded.
    """

    # Determine Episode style and source file
    style, source_file = resolve_source_settings(episode, library)

    # If source already exists, return that (backfill DB record if missing)
    series = episode.series
    if source_file.exists():
        if 'art' not in style:
            existing = (
                db.query(SourceImageModel)
                    .filter_by(episode_id=episode.id)
                    .first()
            )
            if not existing:
                upsert_source_image(db, episode, source_file, source='unknown')
        return f'/source/{series.path_safe_name}/{source_file.name}'

    # Get effective Templates
    global_template, series_template, episode_template =get_effective_templates(
        series, episode, library,
    )

    # Resolve ISP setting
    global_isp = settings.image_source_priority
    image_source_priority = TieredSettings.resolve_singular_setting(
        global_isp,
        getattr(global_template, 'image_source_priority', None),
        getattr(series_template, 'image_source_priority', None),
        series.image_source_priority,
        getattr(episode_template, 'image_source_priority', None),
    ) or global_isp

    if image_source_priority != global_isp:
        log.trace(f'Effective Image Source Priorty: {image_source_priority}')

    # Go through all image sources
    for interface_id in image_source_priority:
        # Skip if this interface cannot be communicated with
        if not (interface := get_interface(interface_id, raise_exc=raise_exc)):
            log.trace(f'Skipping Interface[{interface_id}] - cannot communicate')
            continue
        connection = get_connection(db, interface_id, raise_exc=raise_exc)
        if connection is None:
            continue

        # Art can only be sourced from TMDb and TVDb; skip servers
        if ('art' in style and interface.INTERFACE_TYPE not in ('TMDb', 'TVDb')):
            log.trace(
                f'Cannot source Art images from {interface.INTERFACE_TYPE} - '
                f'skipping'
            )
            continue

        # Try each library of each media servers
        source_image = None
        if isinstance(interface, (EmbyInterface, JellyfinInterface, PlexInterface)):
            for _, library_name in series.get_libraries(interface_id):
                source_image = interface.get_source_image(
                    library_name,
                    series.as_series_info,
                    episode.as_episode_info,
                )
                if source_image:
                    break
        elif isinstance(interface, TMDbInterface):
            skip_localized_images = TieredSettings.resolve_singular_setting(
                connection.skip_localized,
                getattr(global_template, 'skip_localized_images', None),
                getattr(series_template, 'skip_localized_images', None),
                series.skip_localized_images,
                getattr(episode_template, 'skip_localized_images', None),
            )

            # Get art backdrop
            try:
                if 'art' in style:
                    source_image = interface.get_series_backdrop(
                        series.as_series_info,
                        skip_localized_images=skip_localized_images,
                        raise_exc=raise_exc,
                    )
                # Get source image
                else:
                    source_image = interface.get_source_image(
                        series.as_series_info,
                        episode.as_episode_info,
                        skip_localized_images=skip_localized_images,
                        raise_exc=raise_exc,
                    )
            except HTTPException:
                pass
        elif isinstance(interface, TVDbInterface):
            # Get art backdrop
            if 'art' in style:
                source_image = interface.get_series_backdrop(
                    series.as_series_info,
                )
            # Get source image
            else:
                source_image = interface.get_source_image(
                    series.as_series_info,
                    episode.as_episode_info,
                )

        # No source image was returned
        if source_image is None:
            log.trace(
                f'{episode} cannot download Source Image from '
                f'Connection[{interface_id}] {interface.INTERFACE_TYPE}'
            )
            continue

        # Source image is valid, download - error if download fails
        if WebInterface.download_image(source_image, source_file):
            log.debug(
                f'{episode} Downloaded "{source_file.name}" from '
                f'{interface.INTERFACE_TYPE}'
            )
            # Record the source image in the DB for unique-style images
            if 'art' not in style:
                upsert_source_image(
                    db, episode, source_file,
                    source=interface.INTERFACE_TYPE.lower(),
                )
            return f'/source/{series.path_safe_name}/{source_file.name}'

        if raise_exc:
            raise HTTPException(
                status_code=400,
                detail='Unable to download Source Image'
            )

    # No image source returned a valid image, return None
    log.debug(f'{episode} No Source Images found')
    return None


def download_episode_source_images(
        db: Session,
        episode: Episode,
        *,
        raise_exc: bool = False,
    ) -> list[str | None]:
    """
    Download all Source Images for the given Episode.

    Args:
        db: Database to update.
        episode: Episode whose Source Images are being downloaded.
        raise_exc: Whether to raise any HTTPExceptions.

    Returns:
        List of URIs to the Episode source images.

    Raises:
        HTTPException (400): An image cannot be downloaded.
    """

    if episode.series.libraries:
        return [
            download_episode_source_image(
                db, episode, library, raise_exc=raise_exc,
            ) for library in episode.series.libraries
        ]

    return [download_episode_source_image(
        db, episode, None, raise_exc=raise_exc,
    )]


def upsert_source_image(
        db: Session,
        episode: Episode,
        source_file: Path,
        source: str,
    ) -> SourceImageModel:
    """
    Create or update the SourceImage record for the given Episode.
    ImageMagick is called once here (on write) so reads are free.

    Args:
        db: Database to update.
        episode: Episode whose source image record is being upserted.
        source_file: Resolved path to the source image file on disk.
        source: Human-readable origin string, e.g. "tmdb", "upload".

    Returns:
        The created or updated SourceImage ORM object.
    """

    width, height = get_imagemagick_interface().get_image_dimensions(source_file)

    record = (
        db.query(SourceImageModel)
            .filter_by(episode_id=episode.id)
            .first()
    )
    if record:
        record.source_file = str(source_file)
        record.source = source
        record.filesize = source_file.stat().st_size
        record.width = int(width)
        record.height = int(height)
    else:
        record = SourceImageModel(
            episode_id=episode.id,
            source_file=str(source_file),
            source=source,
            filesize=source_file.stat().st_size,
            width=width,
            height=height,
        )
        db.add(record)

    db.commit()
    db.refresh(record)
    return record


def get_source_image(db: Session, episode: Episode) -> SourceImageSchema:
    """
    Get the SourceImage details for the given Episode.

    For unique-style Episodes a DB record is queried so no filesystem
    I/O or ImageMagick subprocess is needed. For art-style Episodes
    (which share a backdrop file and have no DB record) the path is
    resolved on the fly and the file is checked directly.

    Args:
        db: Database session.
        episode: Episode of the Source Image.

    Returns:
        Details of the Source Image for the given Episode.
    """

    # Determine Episode source file (style not needed beyond path)
    _, source_file = resolve_source_settings(episode)

    # Check for a DB record (present for unique-style images only)
    record = (
        db.query(SourceImageModel)
            .filter_by(episode_id=episode.id)
            .first()
    )
    if record:
        return SourceImageSchema(
            episode_id=episode.id,
            season_number=episode.season_number,
            episode_number=episode.episode_number,
            source_file_name=record.file.name,
            source_file=record.source_file,
            source_url=(
                f'/source/{record.file.parent.name}/{record.file.name}'
            ),
            exists=record.exists,
            filesize=record.filesize,
            width=record.width,
            height=record.height,
            created=record.created,
            source=record.source,
        )

    # No DB record — art-style episode or pre-migration file; check disk
    return SourceImageSchema(
        episode_id=episode.id,
        season_number=episode.season_number,
        episode_number=episode.episode_number,
        source_file_name=source_file.name,
        source_file=str(source_file.resolve()),
        source_url=f'/source/{source_file.parent.name}/{source_file.name}',
        exists=source_file.exists(),
    )


def get_series_mask_images(series: Series) -> list[Path]:
    """
    Get a list of all mask images for the given Series.

    Args:
        series: Series whose mask source images to return.

    Returns:
        List of paths to mask images.
    """

    return list(series.source_directory.glob('*mask.png'))
