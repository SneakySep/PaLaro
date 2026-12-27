"""Application-wide structured logging configuration.

Call ``configure_logging()`` once at startup (in ``create_app``) to get
consistent, timestamped, level-filtered log output across all modules. Set
``LOG_JSON=true`` to emit one JSON object per line for log shippers, and use
``X-Request-ID`` to correlate lines from one request.
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from typing import Any

from app.core.config import settings

_request_id: ContextVar[str | None] = ContextVar("palaro_request_id", default=None)


def set_request_id(value: str | None) -> Token[str | None]:
    """Bind a request ID to the current async context."""
    return _request_id.set(value)


def reset_request_id(token: Token[str | None]) -> None:
    """Restore the previous request ID after a request finishes."""
    _request_id.reset(token)


def current_request_id() -> str | None:
    return _request_id.get()


class RequestIdFilter(logging.Filter):
    """Attach the active request ID to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = current_request_id() or "-"
        return True


class TextFormatter(logging.Formatter):
    """Human-readable log line that always includes the request ID."""

    def format(self, record: logging.LogRecord) -> str:
        if not hasattr(record, "request_id"):
            record.request_id = current_request_id() or "-"
        return super().format(record)


class JsonFormatter(logging.Formatter):
    """Single-line JSON records for log aggregation and alerting."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(
                record.created, tz=UTC
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None)
            or current_request_id()
            or "-",
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(
    level: str | None = None,
    *,
    json_format: bool | None = None,
) -> None:
    """Install the console handler once and set the root log level.

    Defaults come from ``LOG_LEVEL`` and ``LOG_JSON`` settings. The handler is
    idempotent (marked with ``_palaro_console``) so repeated ``create_app``
    calls in tests do not duplicate log lines, while third-party handlers
    installed by pytest/uvicorn are left untouched.
    """
    root = logging.getLogger()
    resolved_level = (level or settings.log_level or "INFO").upper()
    resolved_json = settings.log_json if json_format is None else json_format

    existing = next(
        (
            handler
            for handler in root.handlers
            if getattr(handler, "_palaro_console", False)
        ),
        None,
    )
    if existing is not None:
        # Keep the format in sync if settings were changed at runtime.
        existing.setFormatter(
            JsonFormatter() if resolved_json else _text_formatter()
        )
        root.setLevel(resolved_level)
        return

    handler = logging.StreamHandler(sys.stdout)
    handler._palaro_console = True  # type: ignore[attr-defined]
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(JsonFormatter() if resolved_json else _text_formatter())
    root.addHandler(handler)
    root.setLevel(resolved_level)

    # Quiet noisy third-party loggers.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)


def _text_formatter() -> TextFormatter:
    return TextFormatter(
        fmt=(
            "%(asctime)s | %(levelname)-8s | req=%(request_id)s | "
            "%(name)s:%(lineno)d | %(message)s"
        ),
        datefmt="%Y-%m-%d %H:%M:%S",
    )


__all__ = [
    "JsonFormatter",
    "RequestIdFilter",
    "TextFormatter",
    "configure_logging",
    "current_request_id",
    "reset_request_id",
    "set_request_id",
]
