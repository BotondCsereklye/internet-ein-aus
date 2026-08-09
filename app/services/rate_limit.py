from __future__ import annotations

import time
from collections import defaultdict


class RateLimiter:
    """Simple in-memory sliding-window rate limiter."""

    def __init__(self, max_attempts: int = 5, window_seconds: int = 300) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: dict[str, list[float]] = defaultdict(list)

    def is_allowed(self, key: str) -> bool:
        now = time.monotonic()
        self._cleanup(key, now)
        return len(self._attempts[key]) < self.max_attempts

    def record_attempt(self, key: str) -> None:
        self._attempts[key].append(time.monotonic())

    def _cleanup(self, key: str, now: float) -> None:
        self._attempts[key] = [
            t for t in self._attempts[key] if now - t < self.window_seconds
        ]

    def reset(self, key: str) -> None:
        self._attempts.pop(key, None)


login_limiter = RateLimiter(max_attempts=5, window_seconds=300)
api_sync_limiter = RateLimiter(max_attempts=30, window_seconds=60)
