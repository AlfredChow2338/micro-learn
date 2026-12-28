from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, Request

from app.auth import User

DEFAULT_GUEST_LIMIT = 10
DEFAULT_GUEST_WINDOW_SECONDS = 60 * 60
DEFAULT_UPLOAD_LIMIT = 20
DEFAULT_UPLOAD_WINDOW_SECONDS = 60 * 60 * 24
DEFAULT_EVENTS_LIMIT = 60
DEFAULT_EVENTS_WINDOW_SECONDS = 60


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def _env_int(name: str, default: int) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def rate_limit_enabled() -> bool:
    return _env_flag("RATE_LIMIT_ENABLED", True)


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window counter keyed by caller identity."""

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, limit: int, window_seconds: float) -> tuple[bool, int]:
        now = self._clock()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(bucket[0] + window_seconds - now) + 1)
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


_limiter = SlidingWindowRateLimiter()


def reset_rate_limiter() -> None:
    _limiter.reset()


def client_ip(request: Request) -> str:
    """Return the caller IP, trusting X-Forwarded-For only behind the Render proxy."""
    if (os.getenv("RENDER") or "").strip():
        forwarded = (request.headers.get("x-forwarded-for") or "").strip()
        if forwarded:
            first_hop = forwarded.split(",", 1)[0].strip()
            if first_hop:
                return first_hop
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _raise_rate_limited(retry_after: int, detail: str) -> None:
    raise HTTPException(
        status_code=429,
        detail=detail,
        headers={"Retry-After": str(retry_after)},
    )


def enforce_rate_limit(*, key: str, limit: int, window_seconds: float, detail: str) -> None:
    if not rate_limit_enabled():
        return
    allowed, retry_after = _limiter.hit(key, limit, window_seconds)
    if not allowed:
        _raise_rate_limited(retry_after, detail)


def enforce_guest_rate_limit(request: Request) -> None:
    enforce_rate_limit(
        key=f"guest:{client_ip(request)}",
        limit=_env_int("RATE_LIMIT_GUEST_PER_HOUR", DEFAULT_GUEST_LIMIT),
        window_seconds=DEFAULT_GUEST_WINDOW_SECONDS,
        detail="Too many guest sign-in attempts. Try again later.",
    )


def enforce_upload_rate_limit(user: User) -> None:
    enforce_rate_limit(
        key=f"upload:{user.id}",
        limit=_env_int("RATE_LIMIT_UPLOADS_PER_DAY", DEFAULT_UPLOAD_LIMIT),
        window_seconds=DEFAULT_UPLOAD_WINDOW_SECONDS,
        detail="Daily upload limit reached. Try again later.",
    )


def enforce_events_rate_limit(user: User) -> None:
    enforce_rate_limit(
        key=f"events:{user.id}",
        limit=_env_int("RATE_LIMIT_EVENTS_PER_MINUTE", DEFAULT_EVENTS_LIMIT),
        window_seconds=DEFAULT_EVENTS_WINDOW_SECONDS,
        detail="Too many analytics events. Try again later.",
    )
