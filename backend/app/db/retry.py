from collections.abc import Callable
from time import sleep
from typing import TypeVar

from sqlalchemy.exc import OperationalError, PendingRollbackError
from sqlalchemy.orm import Session

from app.logging.logger import log

T = TypeVar('T')

# Fragments of the sqlite3 error messages which indicate a lock conflict
LOCKED_MESSAGES = (
    'database is locked',
    'database table is locked',
    'database is busy',
)


def is_database_locked(exc: Exception) -> bool:
    """
    Determine whether the given Exception was caused by a transient
    SQLite lock conflict (as opposed to some other operational problem
    such as a missing table or disk I/O failure).

    Args:
        exc: Exception to evaluate.

    Returns:
        True if the Exception indicates the database was locked or busy
        (or the Session is awaiting a rollback after such an error).
        False otherwise.
    """

    # Session was left in an invalid state by a prior failure; this is
    # recoverable by rolling back
    if isinstance(exc, PendingRollbackError):
        return True

    if isinstance(exc, OperationalError):
        message = str(getattr(exc, 'orig', exc)).lower()
        return any(fragment in message for fragment in LOCKED_MESSAGES)

    return False


def retry_when_locked(
        operation: Callable[[], T],
        db: Session,
        *,
        description: str = 'Database operation',
        attempts: int = 5,
        base_delay: float = 1.0,
        max_delay: float = 30.0,
    ) -> T:
    """
    Execute the given operation, retrying it with exponential backoff if
    the database is locked. The Session is always rolled back after a
    database error so that its transaction (and any SQLite lock it
    holds) is released before sleeping, and so the retry begins from a
    clean state.

    Note:
        The sqlite3 driver has already waited its configured timeout
        for the lock before raising, so the delays here are intentionally
        short. Since the operation is re-executed from the start, it
        should be safe to run more than once.

    Args:
        operation: Callable (taking no arguments) to execute.
        db: Session being used by the operation.
        description: Description of the operation, used for logging.
        attempts: Maximum number of times to execute the operation.
        base_delay: Seconds to wait after the first failure. This
            doubles after each subsequent failure.
        max_delay: Maximum seconds to wait between attempts.

    Returns:
        The return value of the operation.

    Raises:
        OperationalError: If the error is not related to a lock, or the
            database is still locked after the final attempt.
        PendingRollbackError: If the Session still cannot be used after
            the final attempt.
    """

    for attempt in range(1, attempts + 1):
        try:
            return operation()
        except (OperationalError, PendingRollbackError) as exc:
            # Always release the transaction, even if not retrying
            db.rollback()

            # Re-raise unexpected errors and exhausted retries
            if not is_database_locked(exc) or attempt >= attempts:
                raise

            delay = min(base_delay * 2 ** (attempt - 1), max_delay)
            log.warning(
                f'{description} - database is locked (attempt '
                f'{attempt}/{attempts}), retrying in {delay:.0f}s'
            )
            sleep(delay)

    # Unreachable; loop either returns or raises
    raise RuntimeError('retry_when_locked exited without a result')
