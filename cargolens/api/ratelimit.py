"""Login throttling: slows password guessing without locking legitimate officers out for long.

Failed attempts are counted per client IP and per username in a sliding window. After
MAX_FAILURES in WINDOW_S seconds, further attempts are refused (HTTP 429) until the window
clears. A success resets the username's counter.

The state is in memory, which is right for the single-instance PoC. A multi-instance deployment
would move it to Redis or the database.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

MAX_FAILURES = 5
WINDOW_S = 15 * 60


class LoginLimiter:
    def __init__(self, max_failures: int = MAX_FAILURES, window_s: int = WINDOW_S):
        self.max, self.window = max_failures, window_s
        self._fails: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._fails[key]
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def retry_after(self, *keys: str) -> int:
        """Seconds until a blocked key may try again (0 = allowed)."""
        now = time.monotonic()
        with self._lock:
            waits = [int(self.window - (now - q[0])) + 1 for k in keys if len(q := self._prune(k, now)) >= self.max]
        return max(waits, default=0)

    def fail(self, *keys: str) -> None:
        now = time.monotonic()
        with self._lock:
            for k in keys:
                self._prune(k, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)


limiter = LoginLimiter()
