"""Simple in-memory per-IP sliding-window rate limiter (no extra dependencies)."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Optional

from fastapi import Request


class SlidingWindowRateLimiter:
    """Thread-safe per-key sliding-window limiter kept entirely in process memory."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Record a hit if allowed.

        Returns (allowed, retry_after_seconds). When rate limiting is disabled
        (limit <= 0) this always allows the request.
        """
        if limit <= 0 or window_seconds <= 0:
            return True, 0

        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            # Opportunistically drop stale keys so memory stays bounded.
            if len(self._hits) > 2048:
                stale = [
                    k
                    for k, bucket in self._hits.items()
                    if not bucket or bucket[-1] <= cutoff
                ]
                for stale_key in stale:
                    self._hits.pop(stale_key, None)

            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                return False, retry_after

            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def client_ip_from_request(request: Request) -> str:
    """Best-effort client IP behind the Spaces reverse proxy.

    Uses the right-most X-Forwarded-For hop (appended by the proxy closest to
    the server) so clients cannot trivially bypass limits by prepending a
    spoofed value.
    """
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
        if hops:
            return hops[-1]
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def format_retry_window(seconds: int) -> str:
    if seconds >= 60:
        minutes = max(1, round(seconds / 60))
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    return f"{max(1, seconds)} second{'s' if max(1, seconds) != 1 else ''}"


def enforce_upload_rate_limit(
    request: Request,
    limiter: SlidingWindowRateLimiter,
    *,
    enabled: bool,
    limit: int,
    window_seconds: int,
) -> Optional[tuple[int, str]]:
    """Return (retry_after, message) when the client is rate limited."""
    if not enabled:
        return None
    client_ip = client_ip_from_request(request)
    allowed, retry_after = limiter.check(
        client_ip, limit=limit, window_seconds=window_seconds
    )
    if allowed:
        return None
    wait_text = format_retry_window(retry_after)
    window_text = format_retry_window(window_seconds)
    return (
        retry_after,
        (
            f"You have reached the public demo limit of {limit} uploads per "
            f"{window_text}. Please wait about {wait_text} and try again."
        ),
    )


upload_rate_limiter = SlidingWindowRateLimiter()
