"""In-memory sliding-window rate limiter for the public ticket submission endpoints."""

from __future__ import annotations

import os
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request


class SlidingWindowRateLimiter:
    """Limits requests per client key within a rolling time window."""

    def __init__(self, max_requests: int = 10, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def reset(self) -> None:
        """Clear recorded hits (useful in tests)."""
        with self._lock:
            self._hits.clear()

    def check(self, key: str) -> None:
        """Record a hit for key and raise 429 if limit is exceeded."""
        limit = int(os.environ.get("HELPDESK_RATE_LIMIT", self.max_requests))
        window = int(os.environ.get("HELPDESK_RATE_WINDOW", self.window_seconds))
        now = time.monotonic()
        cutoff = now - window

        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                raise HTTPException(
                    status_code=429,
                    detail="Too many ticket submissions. Please wait a minute and try again.",
                    headers={"Retry-After": str(window)},
                )
            bucket.append(now)


public_rate_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60)


def enforce_public_rate_limit(request: Request) -> None:
    """FastAPI dependency enforcing rate limit by client IP."""
    client_ip = request.client.host if request.client else "unknown"
    public_rate_limiter.check(client_ip)
