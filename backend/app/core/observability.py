"""Request correlation and access logging middleware.

Every HTTP response carries an ``X-Request-ID`` header (echoing a safe
caller-supplied value or generating a fresh one) and every access log line
includes method, path, status, duration, and client IP. The path is logged
without the query string so tokens or filters never leak into logs.

This runs as pure ASGI middleware to avoid buffering streaming responses.
"""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import settings
from app.core.logging import reset_request_id, set_request_id
from app.services.rate_limit import resolve_client_ip

logger = logging.getLogger("app.requests")

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_PROBE_PATHS = frozenset({"/health", "/health/live", "/health/ready"})


class RequestObservabilityMiddleware:
    """Attach a request ID, log the outcome, and expose ``X-Request-ID``."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        supplied = headers.get("x-request-id", "").strip()
        request_id = (
            supplied if _VALID_REQUEST_ID.fullmatch(supplied) else uuid.uuid4().hex
        )
        method = str(scope.get("method", ""))
        path = str(scope.get("path", ""))
        request = Request(scope)
        client = resolve_client_ip(request) or "-"

        token = set_request_id(request_id)
        started = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            elapsed_ms = (time.perf_counter() - started) * 1000
            logger.exception(
                "request failed method=%s path=%s status=500 "
                "duration_ms=%.1f client=%s",
                method,
                path,
                elapsed_ms,
                client,
            )
            raise
        else:
            elapsed_ms = (time.perf_counter() - started) * 1000
            _log_access(
                method=method,
                path=path,
                status=status_code,
                elapsed_ms=elapsed_ms,
                client=client,
            )
        finally:
            reset_request_id(token)


def _log_access(
    *,
    method: str,
    path: str,
    status: int,
    elapsed_ms: float,
    client: str,
) -> None:
    if status >= 500:
        level = logging.ERROR
    elif status >= 400:
        level = logging.WARNING
    elif path in _PROBE_PATHS:
        level = logging.DEBUG
    else:
        level = logging.INFO

    slow = elapsed_ms >= max(1, settings.slow_request_ms)
    if slow and level < logging.WARNING:
        level = logging.WARNING

    message = (
        f"{method} {path} status={status} duration_ms={elapsed_ms:.1f} "
        f"client={client}"
    )
    if slow:
        message += f" slow=true threshold_ms={settings.slow_request_ms}"
    logger.log(level, message)


__all__ = [
    "REQUEST_ID_HEADER",
    "RequestObservabilityMiddleware",
]
