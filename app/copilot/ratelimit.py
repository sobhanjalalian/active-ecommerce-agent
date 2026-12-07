"""A small in-memory sliding-window limiter, per user. Enough for one internal panel.

The table of users is capped (`max_keys`): when it is full the oldest idle users are dropped, so it cannot grow without end.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict


class RateLimiter:
    def __init__(self, max_calls: int = 20, window_s: float = 60.0, max_keys: int = 2000):
        self.max_calls, self.window_s, self.max_keys = max_calls, window_s, max_keys
        self._hits: "OrderedDict[str, list[float]]" = OrderedDict()
        self._lock = threading.Lock()

    def _sweep(self, now: float) -> None:
        for k in [k for k, v in self._hits.items() if not v or now - v[-1] >= self.window_s]:
            del self._hits[k]
        while len(self._hits) > self.max_keys:            # still full of active users: drop the longest idle
            self._hits.popitem(last=False)

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = [t for t in self._hits.get(key, []) if now - t < self.window_s]
            ok = len(hits) < self.max_calls
            if ok:
                hits.append(now)
            self._hits[key] = hits
            self._hits.move_to_end(key)
            if len(self._hits) > self.max_keys:
                self._sweep(now)
            return ok
