"""Small in-process rate limiter for the API.

This is deliberately simple: a fixed-window counter per key, guarded by a lock.
It protects a single-worker deployment from credential stuffing and accidental
expensive loops. Move the counters to Redis before running multiple workers.
"""

from __future__ import annotations

import threading
import time

from fastapi import HTTPException, Request

from app.core.config import settings


class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int):
        super().__init__("rate limit exceeded")
        self.retry_after = max(1, retry_after)


_lock = threading.Lock()
_buckets: dict[str, tuple[int, int]] = {}
_last_sweep = 0.0


def _sweep(now: float, window_seconds: int) -> None:
    """Drop counters from older windows so the dict cannot grow forever."""
    global _last_sweep
    if now - _last_sweep < 300:
        return
    _last_sweep = now
    current = int(now // window_seconds)
    stale = [key for key, (window, _) in _buckets.items() if window < current - 1]
    for key in stale:
        _buckets.pop(key, None)


def check(key: str, limit: int, window_seconds: int | None = None) -> None:
    """Count one hit for ``key``; raise ``RateLimitExceeded`` past the limit."""
    if not settings.rate_limit_enabled or limit <= 0:
        return
    window = window_seconds or settings.rate_limit_window_seconds
    now = time.monotonic()
    window_id = int(now // window)
    with _lock:
        current = _buckets.get(key)
        if current is None or current[0] != window_id:
            _buckets[key] = (window_id, 1)
        elif current[1] + 1 > limit:
            raise RateLimitExceeded(window - int(now % window))
        else:
            _buckets[key] = (window_id, current[1] + 1)
        _sweep(now, window)


def reset() -> None:
    """Clear all counters (used by tests)."""
    with _lock:
        _buckets.clear()


def client_host(request: Request) -> str:
    """Best-effort client IP, trusting the first proxy hop when present."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host[:64] if request.client else "unknown"


def enforce(
    request: Request,
    scope: str,
    *,
    limit: int,
    window_seconds: int | None = None,
    identifier: str | None = None,
) -> None:
    """Convenience wrapper that turns a breach into a 429 HTTPException."""
    key = f"{scope}:{identifier or client_host(request)}"
    try:
        check(key, limit, window_seconds)
    except RateLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail={
                "code": "rate_limited",
                "message": "Too many requests. Wait a moment and try again.",
                "retry_after": exc.retry_after,
            },
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
