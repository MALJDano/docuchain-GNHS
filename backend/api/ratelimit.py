"""
Small in-process sliding-window rate limiter (no extra dependency).

Limits are per process: with several workers the effective limit is
workers x limit. The per-account OTP limits are stored in MongoDB and hold
across workers; this limiter adds a per-client-address bound in front of them.
"""

import threading
import time
from collections import deque


class SlidingWindowLimiter:
    def __init__(self, limit, window_seconds, clock=time.monotonic, max_keys=10000):
        self.limit = limit
        self.window = window_seconds
        self._clock = clock
        self._max_keys = max_keys
        self._hits = {}
        self._lock = threading.Lock()

    def allow(self, key):
        """Record one attempt for `key`; False when the limit is already reached."""
        now = self._clock()
        with self._lock:
            hits = self._hits.get(key)
            if hits is None:
                if len(self._hits) >= self._max_keys:
                    self._prune(now)
                hits = self._hits[key] = deque()
            while hits and now - hits[0] >= self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True

    def _prune(self, now):
        for key in [k for k, h in self._hits.items() if not h or now - h[-1] >= self.window]:
            del self._hits[key]

    def reset(self):
        with self._lock:
            self._hits.clear()
