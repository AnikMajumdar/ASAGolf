"""Structured logs. One JSON object per line on standard error, so a host's log collector can parse them.

Never logged: the Authorization header or any token, cookies, connection strings, and the messages of database errors
(they can name hosts and users). Logged per request: its id, method, route, status, duration, the client address
(used for rate limiting) and the viewer's id (the identity provider's opaque user id).
"""

import json
import logging
import traceback
from datetime import datetime, timezone
from typing import Any

LOGGER_NAME = "asa_golf.api"
logger = logging.getLogger(LOGGER_NAME)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(), "logger": record.name, "event": record.getMessage(),
        }
        payload.update(getattr(record, "fields", {}))
        if record.exc_info and record.exc_info[0] is not None:
            # The exception's type and where it was raised, but not its message, which may hold data or credentials.
            payload["exception"] = record.exc_info[0].__name__
            payload["traceback"] = "".join(traceback.format_tb(record.exc_info[2]))[-4000:]
        return json.dumps(payload, default=str)


def configure_logging(level: str) -> None:
    """Send the API's logs to standard error as JSON lines, once per process."""
    logger.setLevel(level)
    if not any(getattr(handler, "_asa_golf", False) for handler in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        setattr(handler, "_asa_golf", True)
        logger.addHandler(handler)


def log(level: int, event: str, exc_info: bool = False, **fields: Any) -> None:
    logger.log(level, event, exc_info=exc_info, extra={"fields": fields})
