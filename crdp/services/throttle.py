"""Lightweight submission throttling (Streamlit-free).

Two in-memory sliding windows, one per client key and one app-wide, plus a per-email daily limit
checked against the database by SubmissionService. In-memory windows reset on server restart;
the per-email limit doesn't.
"""
from __future__ import annotations

import hashlib
import threading
import time
from collections import defaultdict, deque


def hash_client_key(raw: str) -> str:
    """Client keys (e.g. IP addresses) are hashed so they never appear in logs or audit rows."""
    text = raw if isinstance(raw, str) else ""
    return hashlib.sha256(f"crdp:{text}".encode("utf-8")).hexdigest()[:16]


class SubmissionThrottle:
    WINDOW = 3600.0

    def __init__(self, per_client_per_hour: int, global_per_hour: int):
        self.per_client, self.global_limit = per_client_per_hour, global_per_hour
        self._by_client: dict[str, deque[float]] = defaultdict(deque)
        self._global: deque[float] = deque()
        self._lock = threading.Lock()

    def _trim(self, q: deque[float], now: float) -> None:
        while q and q[0] <= now - self.WINDOW:
            q.popleft()

    def retry_after(self, client_key: str, now: float | None = None) -> float:
        """Seconds until this client may submit again (0 = allowed now)."""
        t = now or time.time()
        with self._lock:
            waits = [0.0]
            cq = self._by_client[client_key]
            self._trim(cq, t)
            if self.per_client > 0 and len(cq) >= self.per_client:
                waits.append(cq[0] + self.WINDOW - t)
            self._trim(self._global, t)
            if self.global_limit > 0 and len(self._global) >= self.global_limit:
                waits.append(self._global[0] + self.WINDOW - t)
            return max(waits)

    def record(self, client_key: str, now: float | None = None) -> None:
        t = now or time.time()
        with self._lock:
            self._by_client[client_key].append(t)
            self._global.append(t)
