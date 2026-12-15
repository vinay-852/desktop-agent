"""Request limits: a fixed-window rate limiter with an explicit retry hint."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable


class RateLimiter:
    """Allow at most ``limit`` requests per ``window_s`` and say when to retry."""

    def __init__(
        self,
        limit: int,
        window_s: float = 60.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        """Configure the window; the clock is injectable for deterministic tests."""
        if limit < 1:
            raise ValueError("rate limit must be at least 1")
        self.limit = limit
        self.window_s = window_s
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._window_start = self._clock()
        self._count = 0

    def check(self) -> float | None:
        """Count one request; return seconds to wait when the window is exhausted."""
        with self._lock:
            now = self._clock()
            if now - self._window_start >= self.window_s:
                self._window_start = now
                self._count = 0
            if self._count >= self.limit:
                return max(self.window_s - (now - self._window_start), 0.0)
            self._count += 1
            return None
