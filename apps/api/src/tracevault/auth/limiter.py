"""A small sliding-window limit: at most N hits per key in the last W seconds.

Kept in this process's memory, which is enough for one server. The daily limit on questions
is counted from the audit log instead, so it survives restarts.
"""

import math
import threading
import time
from collections import deque
from collections.abc import Callable


class RateLimiter:
    def __init__(
        self, limit: int, window_seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limit = limit
        self.window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> int | None:
        """Record an attempt. Returns None if allowed, else the seconds to wait."""
        with self._lock:
            now = self._clock()
            if len(self._hits) > 10_000:  # many made-up names must not fill the memory
                self._hits = {
                    k: q for k, q in self._hits.items() if q and now - q[-1] < self.window
                }
            queue = self._hits.setdefault(key, deque())
            while queue and now - queue[0] >= self.window:
                queue.popleft()
            if len(queue) >= self.limit:
                return max(1, math.ceil(self.window - (now - queue[0])))
            queue.append(now)
            return None

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)
