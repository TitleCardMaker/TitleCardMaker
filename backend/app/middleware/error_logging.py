from collections.abc import Awaitable, Callable
from io import StringIO

from fastapi import Request, Response
from rich.console import Console
from rich.traceback import Traceback

import app.utils.tasks
from app.core.config import config
from app.logging.logger import log


async def log_internal_server_errors(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """
    Middleware to log "enhanced" tracebacks for all uncaught exceptions
    (e.g. internal server errors). This middleware MUST be the last one
    added to the application.
    """

    # Perform request
    try:
        response = await call_next(request)
    except Exception:
        output = StringIO()
        console = Console(file=output)
        width = (config.CONSOLE_LOG_WIDTH or Console().size.width) - 20
        console.print(
            Traceback(
                width=width,
                show_locals=True,
                locals_max_length=32, # Display up to 32 local items
                locals_max_string=1024,
                extra_lines=2, # Display two lines around the error line
                indent_guides=False,
                suppress=app.utils.tasks.TracebackSuppressedPackages,
            )
        )
        # Try and use contextual logger if attached to Request state
        log.exception(f'Internal Server Error\n{output.getvalue()}')
        raise

    return response 
