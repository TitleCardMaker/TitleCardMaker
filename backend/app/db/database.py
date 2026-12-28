from collections.abc import Generator
from re import IGNORECASE
from re import match as _regex_match
from re import sub as re_sub
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.event import listens_for
from sqlalchemy.orm import declarative_base, sessionmaker
from thefuzz.fuzz import partial_token_sort_ratio as partial_ratio
from unidecode import unidecode

from app.core.config import config

# URL of the SQL Database - based on whether in Docker or not
if config.IS_DOCKER:
    SQLALCHEMY_DATABASE_URL = 'sqlite:////config/db.sqlite'
    BLUEPRINT_DATABASE_URL = 'sqlite:////config/.objects/.blueprints.sqlite'
else:
    SQLALCHEMY_DATABASE_URL = 'sqlite:///../config/db.sqlite'
    BLUEPRINT_DATABASE_URL = 'sqlite:///../config/.objects/.blueprints.sqlite'

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    # https://docs.sqlalchemy.org/en/20/core/pooling.html#disconnect-handling-pessimistic
    pool_pre_ping=True,
    # https://docs.sqlalchemy.org/en/20/core/pooling.html#pool-disconnects
    connect_args={'check_same_thread': False, 'timeout': 30},
    echo=any(pkg in config.PACKAGE_LOGGING.lower() for pkg in ['sqlalchemy', 'all']),
    # Do not limit pool overflow since "new" connections are made inside queued
    # BackgroundTasks - see https://docs.sqlalchemy.org/en/20/errors.html for
    # reference
    pool_size=1 if config.TESTING_MODE else 5, max_overflow=-1,
)

# URL to the Blueprints SQL database
blueprint_engine = create_engine(
    BLUEPRINT_DATABASE_URL, connect_args={'check_same_thread': False},
)

# Session makers for connecting to each database
SessionLocal = sessionmaker(
    bind=engine, expire_on_commit=False, autocommit=False, autoflush=False,
)
Base = declarative_base()

BlueprintSessionMaker = sessionmaker(bind=blueprint_engine)
BlueprintBase = declarative_base() 


"""
Create a default __rich_repr__ which all tables subclassing this base
class can utilize for rich output in Tracebacks.
See https://rich.readthedocs.io/en/stable/pretty.html#rich-repr-protocol
"""
def default_rich_repr(self) -> Generator[tuple[str, Any, None]]:
    """
    Print key/value pairs of all non-private, non-None items in this
    class.
    """

    for k, v in sorted(self.__dict__.items()):
        if not k.startswith('_'): # Skip private attributes
            yield k, v, None # Assume all defaults are None
Base.__rich_repr__ = default_rich_repr


"""
Register custom SQL functions for the database.
"""

def regex_replace(pattern: str, repl: str, string: str | None) -> str:
    """Regex replacement function for DB registration"""

    if string is None:
        return ''

    return re_sub(pattern, repl, string, flags=IGNORECASE)

def regex_match(pattern: str, string: str | None) -> bool:
    """Regex match function for DB registration"""

    if string is None:
        return False

    return bool(_regex_match(pattern, string, flags=IGNORECASE))

@listens_for(engine, 'connect')
def register_custom_functions(
        dbapi_connection,
        connection_record, # pylint: disable=unused-argument
    ) -> None:
    """
    When the engine is connected, register the regex replacement
    function (`re_sub`) as `regex_replace`, as well as the
    `partial_ratio` fuzzy-string match function.
    """
    dbapi_connection.create_function('regex_replace', 3, regex_replace)
    dbapi_connection.create_function('regex_match', 2, regex_match)
    dbapi_connection.create_function('partial_ratio', 2, partial_ratio)
    dbapi_connection.create_function(
        'unidecode', 1, lambda s: unidecode(s, errors='preserve')
    )

@listens_for(engine, 'connect')
def set_sqlite_pragmas(
        dbapi_connection,
        connection_record, # pylint: disable=unused-argument
    ) -> None:
    """
    When the engine is connected, enable Write-Ahead Logging so that
    readers no longer block (or get blocked by) the single writer, which
    removes the vast majority of "database is locked" errors. The
    synchronous mode is relaxed to NORMAL, which is safe under WAL.
    """

    cursor = dbapi_connection.cursor()
    cursor.execute('PRAGMA journal_mode=WAL')
    cursor.execute('PRAGMA synchronous=NORMAL')
    cursor.close()

@listens_for(blueprint_engine, 'connect')
def register_custom_functions_blueprints(
        dbapi_connection,
        connection_record, # pylint: disable=unused-argument
    ) -> None:
    """When the engine is connected, register the `regex_replace` function"""
    dbapi_connection.create_function('regex_replace', 3, regex_replace)


__all__ = [
    'Base',
    'BlueprintBase',
    'BlueprintSessionMaker',
    'SessionLocal',
    'engine',
]
