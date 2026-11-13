from datetime import timedelta
from time import sleep

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy.exc import OperationalError, PendingRollbackError
from sqlalchemy.orm import Session

from app.core.cards import delete_cards
from app.core.series import add_series, delete_series
from app.db.query import get_all_templates, get_interface
from app.db.retry import retry_when_locked
from app.dependencies import get_database
from app.logging.logger import log
from app.models.card import Card
from app.models.connection import Connection
from app.models.loaded import Loaded
from app.models.series import Series, Library
from app.models.sync import Sync
from app.schemas.series import NewSeries
from app.schemas.sync import (
    NewEmbySync,
    NewJellyfinSync,
    NewPlexSync,
    NewSonarrSync
)
from app.settings import settings

CURRENTLY_RUNNING_SYNC: int | None = None


def sync_all() -> None:
    """
    Schedule-able function to run all defined Syncs in the Database.
    """

    global CURRENTLY_RUNNING_SYNC

    # Wait if there is a Sync currently running
    attempts = 5
    while CURRENTLY_RUNNING_SYNC is not None and attempts > 0:
        log.debug('Sync is current running, waiting..')
        sleep(60)
        attempts -= 1

    try:
        with next(get_database()) as db:
            # Exit if there are no Syncs
            if not (syncs := db.query(Sync).all()):
                return None

            # Run each Sync, retrying it if the database is locked
            for sync in syncs:
                try:
                    retry_when_locked(
                        lambda sync=sync: run_sync(db, sync),
                        db,
                        description=f'{sync} Sync',
                    )
                except HTTPException as exc:
                    log.exception(f'{sync} Error Syncing - {exc.detail}')
                except (OperationalError, PendingRollbackError):
                    log.exception(f'{sync} Database error while Syncing')
                finally:
                    # Never leave a Sync marked as running after it ends
                    CURRENTLY_RUNNING_SYNC = None

            # Remove un-synced Series if toggled
            if settings.delete_unsynced_series:
                try:
                    retry_when_locked(
                        lambda: _delete_unsynced_series(db),
                        db,
                        description='Unsynced Series deletion',
                    )
                except (OperationalError, PendingRollbackError):
                    log.exception('Database error deleting unsynced Series')
    finally:
        CURRENTLY_RUNNING_SYNC = None


def _delete_unsynced_series(db: Session) -> None:
    """
    Delete all Series (and their Cards) which have not been associated
    with a Sync for longer than the configured retention period.

    Args:
        db: Database to query for and delete Series from.
    """

    # Require Series to be unsynced for the configured number of days
    cutoff = (
        settings.config.now()
        - timedelta(days=settings.config.UNSYNCED_SERIES_RETENTION_DAYS)
    )

    # Delete all Series which do not have an associated Sync
    to_delete = (
        db.query(Series)
            .filter(Series.sync_id.is_(None))
            .filter(Series.last_synced < cutoff)
            .all()
    )
    for series in to_delete:
        # Delete Cards and Loaded objects
        delete_cards(
            db,
            db.query(Card).filter_by(series_id=series.id),
            db.query(Loaded).filter_by(series_id=series.id),
            commit=False,
        )
        # Delete Series itself
        delete_series(db, series, commit_changes=False)
    db.commit()


def add_sync(
        db: Session,
        new_sync: NewEmbySync | NewJellyfinSync | NewPlexSync | NewSonarrSync,
    ) -> Sync:
    """
    Add the given Sync to the database.

    Args:
        db: Database to query for Templates and add the Sync to.
        new_sync: New Sync definition to add to the database.

    Returns:
        Newly created Sync object.
    """

    # Verify all Templates exists, raise 404 if DNE
    new_sync_dict = new_sync.model_dump()
    templates = get_all_templates(db, new_sync_dict)

    # Create DB entry from Pydantic model, add to database
    sync = Sync(**new_sync_dict)
    db.add(sync)
    db.commit()

    # Add Templates
    sync.assign_templates(templates)
    db.commit()

    return sync


def get_sonarr_libraries(
        db: Session,
        directory: str,
        connection: Connection,
    ) -> list[Library]:
    """
    Get all Sonarr libraries for the given directory, as determined by
    the given Connection.

    Args:
        db: Database to query for Connections.
        directory: Directory to get libraries for.
        connection: Connection to use to get libraries.

    Returns:
        List of all Sonarr libraries for the given directory.
    """

    # Determine libraries using this Connection
    libraries: list[Library] = []
    for interface_id, library in connection.determine_libraries(directory):
        # Get Connection of this library
        if (interface := db.get(Connection, interface_id)) is None:
            log.error((
                f'No Connection of ID {interface_id} - cannot assign '
                f'library'
            ))
            continue

        libraries.append(Library(
            interface=interface.interface_type, # type: ignore
            interface_id=interface_id,
            name=library,
        ))

    return libraries


def run_sync(
        db: Session,
        sync: Sync,
        background_tasks: BackgroundTasks | None = None,
    ) -> list[Series]:
    """
    Run the given Sync. This adds any missing Series from the given Sync
    to the Database. Any newly added Series have their database ID's
    set, and a poster and logo are downloaded.

    Args:
        db: Database to query for existing Series.
        sync: Sync to run.
        background_tasks: BackgroundTasks to add tasks to for any newly
            added Series.

    Returns:
        List of all newly added Series.
    """

    # Mark Sync as running
    global CURRENTLY_RUNNING_SYNC
    CURRENTLY_RUNNING_SYNC = sync.id

    # Get specified Interface
    interface = get_interface(sync.interface_id, raise_exc=True)

    # Get this Interface's Connection
    if (connection := sync.connection) is None:
        log.error(f'Unable to communicate with {sync.interface}')
        CURRENTLY_RUNNING_SYNC = None
        raise HTTPException(
            status_code=404,
            detail=f'Unable to communicate with {sync.interface}',
        )

    # Query interface for the indicated subset of Series
    log.debug(f'{sync} starting to query {sync.interface}[{sync.interface_id}]')
    all_series = interface.get_all_series(**sync.sync_kwargs)
    log.trace(f'{sync} returned {len(all_series)} Series')

    # Process all Series returned by Sync
    added: list[NewSeries] = []
    existing_series: set[Series] = set()
    for series_info, lib_or_dir in all_series:
        # Look for existing Series
        existing = (
            db.query(Series)
                .filter(series_info.filter_conditions(Series))
                .first()
        )

        # Determine this Series' libraries
        if sync.interface == 'Sonarr':
            libraries = get_sonarr_libraries(db, lib_or_dir, connection)
        else:
            libraries = [Library(
                interface=sync.interface,
                interface_id=sync.interface_id,
                name=lib_or_dir
            )]

        # If already exists in Database, update IDs and libraries then skip
        if existing:
            existing_series.add(existing)
            # Assign Sync ID if one does not already exist
            existing.sync_id = existing.sync_id or sync.id
            existing.last_synced = settings.config.now()

            # Add any new libraries
            for new in libraries:
                exists = any(
                    new['interface_id'] == existing_library['interface_id']
                    and new['name'] == existing_library['name']
                    for existing_library in existing.libraries
                )
                if not exists:
                    existing.libraries.append(new)
                    log.debug(f'Added Library "{new["name"]}" to {existing}')

            # Update IDs
            existing.update_from_series_info(series_info)
            db.commit()
        # Create NewSeries for this entry
        else:
            added.append(NewSeries(
                name=series_info.name,
                year=series_info.year,
                status='unmonitored' if sync.add_as_unmonitored else 'monitored',
                libraries=libraries,
                **series_info.ids,
                sync_id=sync.id, template_ids=sync.template_ids,
                last_synced=settings.config.now(),
            ))

    # Nothing added, log
    if not added:
        log.info(f'{sync} no new Series synced')

    # Clear the Sync ID of all Series which were not in the latest Sync
    if settings.delete_unsynced_series:
        for series in sync.series:
            if series not in existing_series:
                series.sync_id = None
                log.debug(f'Series[{series.id}].sync_id = None')
        db.commit()

    # Process each newly added Series
    CURRENTLY_RUNNING_SYNC = None
    return [
        add_series(new_series, background_tasks, db)
        for new_series in added
    ]
