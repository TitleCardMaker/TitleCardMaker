from re import compile as re_compile
from re import match
from typing import TYPE_CHECKING, TypedDict

from plexapi.video import Show as PlexShow
from sqlalchemy import ColumnElement, and_, func, or_
from sqlalchemy import false as sql_false

from app.info.base import DatabaseInfoContainer, InterfaceID
from app.interfaces.schemas.sonarr import SeriesResource
from app.utils.paths import CleanPath

if TYPE_CHECKING:
    from app.interfaces.schemas.emby import ItemDetails as EmbyItemDetails
    from app.interfaces.schemas.jellyfin import (
        ItemDetails as JellyfinItemDetails,
    )
    from app.models.series import Series


# pylint: disable=missing-class-docstring
class SeriesCharacteristics(TypedDict):
    series_name: str
    series_year: int


class SeriesIDs(TypedDict):
    emby_id: str
    imdb_id: str | None
    jellyfin_id: str
    sonarr_id: str
    tmdb_id: int | None
    tvdb_id: int | None
    tvrage_id: int | None
# pylint: enable=missing-class-docstring

class SeriesInfo(DatabaseInfoContainer):
    """
    Static information that is tied to a single Series.
    """

    """How Emby and Jellyfin store datetimes"""
    AIRDATE_FORMAT = '%Y-%m-%dT%H:%M:%S.%f000000Z'

    """Regex to match name + year from given full name"""
    __FULL_NAME_REGEX = re_compile(r'^(.*?)\s+\((\d{4})\)$')

    __slots__ = (
        'clean_name',
        'emby_id',
        'full_name',
        'imdb_id',
        'jellyfin_id',
        'match_name',
        'match_titles',
        'name',
        'sonarr_id',
        'tmdb_id',
        'tvdb_id',
        'tvrage_id',
        'year',
    )
    

    def __init__(self,
            name: str,
            year: int | None = None,
            *,
            emby_id: str | None = None,
            imdb_id: str | None = None,
            jellyfin_id: str | None = None,
            sonarr_id: str | None  =None,
            tmdb_id: int | str | None = None,
            tvdb_id: int | None = None,
            tvrage_id: int | None = None,
            match_titles: bool | None = True,
        ) -> None:
        """
        Create a SeriesInfo object that defines a series described by
        all of  these attributes.

        Args:
            name: Name of the series. Can be just the name, or a full
                name of the series and year like "name (year)".
            year: Year of the series. Can be omitted if a year is
                provided from the name.
            emby_id: Emby ID of the series.
            imdb_id: IMDb ID of the series.
            jellyfin_id: Jellyfin ID of the series.
            sonarr_id: Sonarr ID of the series.
            tmdb_id: TMDb ID of the series.
            tvdb_id: TVDb ID of the series.
            tvrage_id: TVRage ID of the series.
            match_titles: Whether to match titles when comparing
                episodes for this series.

        Raises:
            ValueError: If no year is provided or one cannot be
                determined.
        """

        # Parse arguments into attributes
        self.name = name
        self.year = year
        self.emby_id = InterfaceID(emby_id)
        self.imdb_id: str | None = None
        self.jellyfin_id = InterfaceID(jellyfin_id)
        self.sonarr_id = InterfaceID(sonarr_id)
        self.tmdb_id: int | None = None
        self.tvdb_id: int | None = None
        self.tvrage_id: int | None = None
        self.match_titles = match_titles

        self.set_imdb_id(imdb_id)
        self.set_tmdb_id(tmdb_id)
        self.set_tvdb_id(tvdb_id)
        self.set_tvrage_id(tvrage_id)

        # If no year was specified, parse from name as "name (year)"
        if (self.year is None
            and (group := match(self.__FULL_NAME_REGEX,self.name)) is not None):
            self.name = str(group.group(1))
            self.year = int(group.group(2))

        # If year still isn't specified, error
        if self.year is None:
            raise ValueError('Year not provided')

        self.year = int(self.year)
        self.update_name(self.name)


    def __repr__(self) -> str:
        """Returns an unambiguous string representation of the object."""

        ret = '<SeriesInfo'
        for attr in self.__slots__:
            ret += f' {attr}={getattr(self, attr)!r}'

        return f'{ret}>'


    def __str__(self) -> str:
        """Returns a string representation of the object."""

        return self.full_name


    def __eq__(self, other: 'SeriesInfo | object') -> bool:
        """
        Returns whether the given SeriesInfo object corresponds to the
        same series. This comparison prioritizes ID matches, and gives
        lower priority to name and year matching.

        Args:
            other: Other SeriesInfo object to compare.

        Returns:
            True if any database IDs match or there is an exact name
            and year match. False otherwise.
        """

        # Verify the comparison is another SeriesInfo object
        if not isinstance(other, SeriesInfo):
            return False

        # Count how many IDs match and contradict
        id_matches, id_mismatches = 0, 0
        for this_id, other_id in [
            (self.emby_id, other.emby_id),
            (self.imdb_id, other.imdb_id),
            (self.jellyfin_id, other.jellyfin_id),
            (self.sonarr_id, other.sonarr_id),
            (self.tmdb_id, other.tmdb_id),
            (self.tvdb_id, other.tvdb_id),
            (self.tvrage_id, other.tvrage_id),
        ]:
            # Interface ID comparison
            if (isinstance(this_id, InterfaceID)
                and isinstance(other_id, InterfaceID)
            ):
                # If neither ID is actually defined, skip this
                if not this_id or not other_id:
                    continue
                if this_id.equals(other_id):
                    id_matches += 1
                # Do not increment mismatch because interface IDs are
                # not strictly comparable
                continue

            # Regular ID comparison - if this ID is defined and matches,
            # count it
            if this_id is not None and this_id == other_id:
                id_matches += 1
            # Both IDs are defined but do not match, count as mismatch
            elif (this_id is not None
                and other_id is not None
                and this_id != other_id
            ):
                id_mismatches += 1

        # More than one ID match is an equality, one match and a name
        # match is equality; otherwise, more than one ID mismatch is not
        # a match
        if (
            (id_matches > 1 and id_matches > id_mismatches)
            or (id_matches == 1 and self.match_name == other.match_name)
        ):
            return True
        if id_mismatches > 1:
            return False

        # Require title and year match
        return self.match_name == other.match_name and self.year == other.year


    @classmethod
    def from_series_infos(
            cls,
            primary: 'SeriesInfo',
            *series_infos: 'SeriesInfo',
        ) -> 'SeriesInfo':
        """
        Construct a SeriesInfo object from all the given objects. This
        takes `primary` as the base info (name, year, etc.), and then
        adds the ID's from the other infos.

        Args:
            primary: Base info.
            series_infos: Any number of infos whose ID's to utilize in
                the construction of the resulting SeriesInfo object.
                ID's are taken in priority sequentially.

        Returns:
            SeriesInfo object with the name/year of `primary`, but the
            combined ID's of all infos. 
        """

        series_info = cls(
            primary.name, primary.year,
            emby_id=str(primary.emby_id),
            imdb_id=primary.imdb_id,
            jellyfin_id=str(primary.jellyfin_id),
            sonarr_id=str(primary.sonarr_id),
            tmdb_id=primary.tmdb_id,
            tvdb_id=primary.tvdb_id,
            tvrage_id=primary.tvrage_id,
            match_titles=primary.match_titles,
        )

        for info in series_infos:
            series_info.copy_ids(info)

        return series_info


    @classmethod
    def from_emby_info(
            cls,
            info: 'EmbyItemDetails',
            /,
            interface_id: int,
            library_name: str,
        ) -> 'SeriesInfo':
        """
        Create a SeriesInfo object from the given emby series data (from
        the `/Items/` endpoint).

        Args:
            info: Dictionary of series info.
            interface_id: ID of the Emby interface whose data is being
                parsed.
            library_name: Name of the library associated with this
                Series.

        Returns:
            SeriesInfo object defining the given data.
        """

        return cls(
            info.name,
            None if info.premiere_date is None else info.premiere_date.year,
            emby_id=f'{interface_id}:{library_name}:{info.id}',
            imdb_id=info.provider_ids.get('Imdb'),
            tmdb_id=info.provider_ids.get('Tmdb'),
            tvdb_id=info.provider_ids.get('Tvdb'), # type: ignore
            tvrage_id=info.provider_ids.get('TvRage'), # type: ignore
        )


    @classmethod
    def from_jellyfin_info(
            cls,
            info: 'JellyfinItemDetails',
            interface_id: int,
            library_name: str,
        ) -> 'SeriesInfo':
        """
        Create a SeriesInfo object from the given Jellyfin series data
        (from the `/Items/` endpoint).

        Args:
            info: Dictionary of series info.
            interface_id: ID of the Jellyfin interface whose data is
                being parsed.
            library_name: Name of the library associated with this
                Series.

        Returns:
            SeriesInfo object defining the given data.
        """

        return cls(
            info.name,
            None if info.premiere_date is None else info.premiere_date.year,
            jellyfin_id=f'{interface_id}:{library_name}:{info.id}',
            imdb_id=info.provider_ids.get('Imdb'),
            tmdb_id=info.provider_ids.get('Tmdb'), # type: ignore
            tvdb_id=info.provider_ids.get('Tvdb'), # type: ignore
            tvrage_id=info.provider_ids.get('TvRage'), # type: ignore
        )


    @classmethod
    def from_plex_show(cls, plex_show: PlexShow) -> 'SeriesInfo':
        """
        Create a SeriesInfo object from a `plexapi.video.Show` object.

        Args:
            plex_show: Show to create an object from. Any available
                GUID's are utilized.

        Returns:
            SeriesInfo object defining the given show.
        """

        # Create SeriesInfo for this show
        series_info = cls(plex_show.title, int(plex_show.year))

        # Add any GUIDs as database ID's
        for guid in plex_show.guids:
            if 'imdb://' in guid.id:
                series_info.set_imdb_id(guid.id[len('imdb://'):])
            elif 'tmdb://' in guid.id:
                series_info.set_tmdb_id(int(guid.id[len('tmdb://'):]))
            elif 'tvdb://' in guid.id:
                series_info.set_tvdb_id(int(guid.id[len('tvdb://'):]))

        return series_info


    @classmethod
    def from_sonarr_resource(cls,
            resource: SeriesResource,
            interface_id: int,
        ) -> 'SeriesInfo':
        """
        Create a SeriesInfo object from a `SeriesResource` object.

        Args:
            resource: SeriesResource to create an object from.
            interface_id: ID of the Sonarr interface whose data is being
                parsed.

        Returns:
            SeriesInfo object defining the given resource.
        """

        return cls(
            resource.title or '',
            resource.year,
            imdb_id=resource.imdb_id,
            sonarr_id=f'{interface_id}:{resource.id}' if resource.id else None,
            tvdb_id=resource.tvdb_id,
            tvrage_id=resource.tvrage_id,
        )


    @property
    def ids(self) -> SeriesIDs:
        """Dictionary of IDs for this object."""

        return {
            'emby_id': str(self.emby_id),
            'imdb_id': self.imdb_id,
            'jellyfin_id': str(self.jellyfin_id),
            'sonarr_id': str(self.sonarr_id),
            'tmdb_id': self.tmdb_id,
            'tvdb_id': self.tvdb_id,
            'tvrage_id': self.tvrage_id,
        }


    @property
    def emby_provider_id_string(self) -> str | None:
        """
        The Emby provider ID string of this series.

        >>> series = SeriesInfo('_', 2024, imdb_id='tt1234', tmdb_id=987)
        >>> series.emby_provider_id_string
        'imdb.tt1234,tmdb.987'

        >>> SeriesInfo('_', 2024).emby_provider_id_string
        None
        """

        ids: list[str] = []
        if self.imdb_id:
            ids.append(f'imdb.{self.imdb_id}')
        if self.tmdb_id:
            ids.append(f'tmdb.{self.tmdb_id}')
        if self.tvdb_id:
            ids.append(f'tvdb.{self.tvdb_id}')

        return ','.join(ids) if ids else None


    def update_name(self, name: str) -> None:
        """
        Update all names for this series.

        Args:
            name: The new name of the series info.
        """

        # If the given name already has the year, remove it
        name = str(name)
        if (group := match(rf'^(.*?)\s+\({self.year}\)$', name)) is not None:
            self.name = group.group(1)
        else:
            self.name = name

        # Set full name
        self.full_name = f'{self.name} ({self.year})'

        # Set match names
        self.match_name = self.get_matching_title(self.name)

        # Set folder-safe name
        self.clean_name = CleanPath.sanitize_name(self.name)


    def set_emby_id(self,
            emby_id: int | None,
            interface_id: int,
            library_name: str,
        ) -> None:
        """Set this object's Emby ID - see `_update_attribute()`."""

        self._update_attribute(
            'emby_id', emby_id,
            interface_id=interface_id, library_name=library_name,
        )


    def set_imdb_id(self, imdb_id: str | None) -> None:
        """Set this object's IMDb ID - see `_update_attribute()`."""

        self._update_attribute('imdb_id', imdb_id, type_=str)


    def set_jellyfin_id(self,
            jellyfin_id: str | None,
            interface_id: int,
            library_name: str,
        ) -> None:
        """Set this object's Jellyfin ID - see `_update_attribute()`."""

        self._update_attribute(
            'jellyfin_id', jellyfin_id,
            interface_id=interface_id, library_name=library_name,
        )


    def set_sonarr_id(self,
            sonarr_id: int | None,
            interface_id: int,
        ) -> None:
        """Set this object's Sonarr ID - see `_update_attribute()`."""

        self._update_attribute(
            'sonarr_id', sonarr_id, interface_id=interface_id
        )


    def set_tmdb_id(self, tmdb_id: int | str | None) -> None:
        """Set this object's TMDb ID - see `_update_attribute()`."""

        if isinstance(tmdb_id, str):
            # "123456"
            if all(ch.isdigit() for ch in str(tmdb_id)):
                tmdb_id = int(tmdb_id)
            # "../the-title/123456"; this must go before "-" IDs because
            # they may contain hyphens between words
            elif '/' in tmdb_id:
                try:
                    tmdb_id = int(tmdb_id.rsplit('/', maxsplit=1)[-1])
                except ValueError:
                    pass
            # "123456-the-title"
            elif '-' in tmdb_id:
                try:
                    tmdb_id = int(tmdb_id.split('-', maxsplit=1)[0])
                except ValueError:
                    pass

        self._update_attribute('tmdb_id', tmdb_id, type_=int)


    def set_tvdb_id(self, tvdb_id: int | None) -> None:
        """Set this object's TVDb ID - see `_update_attribute()`."""

        self._update_attribute('tvdb_id', tvdb_id, type_=int)


    def set_tvrage_id(self, tvrage_id: int | None) -> None:
        """Set this object's TVRage ID - see `_update_attribute()`."""

        self._update_attribute('tvrage_id', tvrage_id, type_=int)


    @staticmethod
    def get_matching_title(text: str) -> str:
        """
        Remove all non A-Z characters from the given title.

        Args:
            text: The title to strip of special characters.

        Returns:
            The input `text` with all non A-Z characters removed.
        """

        return ''.join(filter(str.isalnum, text)).lower()


    def matches(self, *names: str) -> bool:
        """
        Get whether any of the given names match this Series.

        Args:
            names: The names to check

        Returns:
            True if any of the given names match this series, False
            otherwise.
        """

        return (
            any(name in (self.full_name, self.name) for name in names)
            or any(
                name == self.match_name
                for name in map(self.get_matching_title, names)
            )
        )


    def filter_conditions(self,
            SeriesModel: 'type[Series]',
        ) -> ColumnElement[bool]:
        """
        Get the SQLAlchemy Query condition for this object.

        Args:
            SeriesModel: Series model to utilize for Query conditions.

        Returns:
            Query condition for this object. This includes an OR for any
            (non-None) database ID matches as well as a year+name match.
        """

        # Conditions to filter by database ID
        id_conditions = []
        if self.emby_id and hasattr(SeriesModel, 'emby_id'):
            id_conditions.append(func.regex_match(
                fr'(?:^|\D){self.emby_id}(?!\d)', SeriesModel.emby_id,
            ))
        if self.imdb_id and hasattr(SeriesModel, 'imdb_id'):
            id_conditions.append(SeriesModel.imdb_id==self.imdb_id)
        if self.jellyfin_id and hasattr(SeriesModel, 'jellyfin_id'):
            id_conditions.append(func.regex_match(
                fr'(?:^|\D){self.jellyfin_id}(?!\d)', SeriesModel.jellyfin_id
            ))
        if self.sonarr_id and hasattr(SeriesModel, 'sonarr_id'):
            id_conditions.append(func.regex_match(
                fr'(?:^|\D){self.sonarr_id}(?!\d)', SeriesModel.sonarr_id
            ))
        if self.tmdb_id and hasattr(SeriesModel, 'tmdb_id'):
            id_conditions.append(SeriesModel.tmdb_id==self.tmdb_id)
        if self.tvdb_id and hasattr(SeriesModel, 'tvdb_id'):
            id_conditions.append(SeriesModel.tvdb_id==self.tvdb_id)
        if self.tvrage_id and hasattr(SeriesModel, 'tvrage_id'):
            id_conditions.append(SeriesModel.tvrage_id==self.tvrage_id)

        # If >1 ID condition is present, require any two ID match to
        # prevent failed matches caused by single ID collision
        expressions: list[ColumnElement[bool]] = []
        if len(id_conditions) >= 2:
            for i, condition in enumerate(id_conditions):
                for j in range(i + 1, len(id_conditions)):
                    expressions.append(and_(condition, id_conditions[j]))

        return or_(
            # At least two ID matches; add false() in case no expressions
            or_(sql_false(), *expressions),
            # Any single ID match and name OR year match
            and_(
                or_(sql_false(), *id_conditions),
                or_(
                    SeriesModel.name==self.name,
                    SeriesModel.year==self.year,
                )
            ),
            # Name and year both match
            and_(
                SeriesModel.name==self.name,
                SeriesModel.year==self.year,
            ),
        )
