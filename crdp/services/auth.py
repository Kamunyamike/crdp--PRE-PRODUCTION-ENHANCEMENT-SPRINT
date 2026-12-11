"""Admin authentication primitives (pure; session storage lives in the UI layer)."""
from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass, field


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def verify_password(candidate: str, settings) -> bool:
    """Constant-time check against ADMIN_PASSWORD_SHA256 (preferred) or ADMIN_PASSWORD."""
    if not candidate:
        return False
    if settings.admin_password_sha256:
        return hmac.compare_digest(sha256_hex(candidate), settings.admin_password_sha256)
    if settings.admin_password:
        return hmac.compare_digest(candidate.encode(), str(settings.admin_password).encode())
    return False


@dataclass
class AdminSessionState:
    authenticated: bool = False
    actor: str = ""
    last_activity: float = 0.0
    login_at: float = field(default=0.0)

    def is_expired(self, timeout_minutes: int, now: float | None = None) -> bool:
        if not self.authenticated:
            return True
        return (now or time.time()) - self.last_activity > timeout_minutes * 60

    def touch(self, now: float | None = None) -> None:
        self.last_activity = now or time.time()

    def login(self, actor: str, now: float | None = None) -> None:
        t = now or time.time()
        self.authenticated, self.actor = True, actor
        self.login_at = self.last_activity = t

    def logout(self) -> None:
        self.authenticated, self.actor = False, ""


class LoginThrottle:
    """Process-wide failed-login counter. Session state alone can be reset by reloading the page,
    so lockout is enforced here (one instance per server process via st.cache_resource)."""

    def __init__(self, max_attempts: int, lockout_minutes: int):
        import threading

        self.max_attempts, self.lockout_seconds = max_attempts, lockout_minutes * 60
        self._failures: list[float] = []
        self._locked_until = 0.0
        self._lock = threading.Lock()

    def is_locked(self, now: float | None = None) -> float:
        """Seconds remaining in lockout (0 if not locked)."""
        t = now or time.time()
        return max(0.0, self._locked_until - t)

    def record_failure(self, now: float | None = None) -> None:
        t = now or time.time()
        with self._lock:
            window = t - self.lockout_seconds
            self._failures = [f for f in self._failures if f > window] + [t]
            if len(self._failures) >= self.max_attempts:
                self._locked_until = t + self.lockout_seconds
                self._failures.clear()

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()
