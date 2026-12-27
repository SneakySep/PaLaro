"""Small in-process rate limiter for the API.

This is deliberately simple: a fixed-window counter per key, guarded by a lock.
It protects a single-worker deployment from credential stuffing and accidental
expensive loops. Move the counters to Redis before running multiple workers.
"""

from __future__ import annotations

import ipaddress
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


def _parse_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    candidate = value.strip()
    if candidate.startswith("[") and "]" in candidate:
        candidate = candidate[1 : candidate.index("]")]
    elif candidate.count(":") == 1 and "." in candidate:
        # IPv4 with a port (e.g. from a non-standard proxy header).
        candidate = candidate.rsplit(":", 1)[0]
    try:
        return ipaddress.ip_address(candidate)
    except ValueError:
        return None


def _trusted_networks() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for entry in settings.trusted_proxies:
        raw = str(entry).strip()
        if not raw:
            continue
        try:
            networks.append(ipaddress.ip_network(raw, strict=False))
        except ValueError:
            continue
    return networks


def _is_trusted(
    address: ipaddress.IPv4Address | ipaddress.IPv6Address,
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> bool:
    return any(
        address.version == network.version and address in network
        for network in networks
    )


def resolve_client_ip(request: Request) -> str | None:
    """Return the client IP, honouring X-Forwarded-For only from a trusted peer.

    Proxy chains append the address they saw to the right of the header. Walk
    right-to-left, skipping trusted proxy hops, and take the first untrusted
    address. Header values are ignored completely when the socket peer is not
    a configured trusted proxy, which stops direct clients spoofing their IP.
    """
    direct = request.client.host if request.client else None
    if not direct:
        return None
    peer = _parse_ip(direct)
    if peer is None:
        return direct[:64]
    networks = _trusted_networks()
    if not _is_trusted(peer, networks):
        return str(peer)[:64]
    forwarded = request.headers.get("x-forwarded-for") or ""
    for hop in reversed(forwarded.split(",")):
        parsed = _parse_ip(hop)
        if parsed is None:
            continue
        if _is_trusted(parsed, networks):
            continue
        return str(parsed)[:64]
    return str(peer)[:64]


def client_host(request: Request) -> str:
    """Stable client IP for logs and rate-limit buckets."""
    return resolve_client_ip(request) or "unknown"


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
