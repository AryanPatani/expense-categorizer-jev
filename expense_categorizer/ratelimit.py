"""In-memory sliding-window rate limiter. One instance per app: limits reset on
restart, are not shared between instances, and key on request.client.host
(behind a proxy that does not set it distinctly, all users may share one IP).
"""
from __future__ import annotations

import threading
import time


class RateLimiter:
    """Thread-safe. allow() returns (True, 0.0), or (False, retry-after seconds)."""

    _SWEEP_EVERY = 256  # full prune of stale keys once this many checks have run

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}
        self._calls = 0

    def allow(self, key: str, limit: int, window_s: float) -> tuple[bool, float]:
        """Record one hit if under the limit. Denied hits record nothing."""
        now = self._clock()
        cutoff = now - window_s
        with self._lock:
            times = [t for t in self._hits.get(key, []) if t > cutoff]
            if len(times) >= limit:
                self._hits[key] = times
                return False, max(times[0] + window_s - now, 0.0)
            times.append(now)
            self._hits[key] = times
            self._calls += 1
            if self._calls % self._SWEEP_EVERY == 0:
                self._sweep_locked(cutoff)
            return True, 0.0

    def blocked_for(self, key: str, limit: int, window_s: float) -> float:
        """Seconds until room frees up, or 0.0 if under the limit. Records nothing."""
        now = self._clock()
        with self._lock:
            times = sorted(t for t in self._hits.get(key, []) if t > now - window_s)
            if len(times) < limit:
                return 0.0
            return max(times[0] + window_s - now, 0.0)

    def _sweep_locked(self, cutoff: float) -> None:
        stale = [k for k, times in self._hits.items() if not any(t > cutoff for t in times)]
        for k in stale:
            del self._hits[k]
