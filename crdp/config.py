"""Settings from Streamlit Secrets (preferred) or environment variables. Never hardcode secrets."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
QUESTIONNAIRE_DIR = ROOT / "questionnaires"
CONFIG_DIR = ROOT / "config"


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Minimal .env loader (KEY=VALUE per line). Existing environment variables are not overridden."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.split(" #", 1)[0].strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


def _secrets() -> dict[str, Any]:
    try:
        import streamlit as st

        # st.secrets raises if no secrets.toml exists
        return {k: st.secrets[k] for k in st.secrets.keys()}
    except Exception:
        return {}


def _get(src: dict[str, Any], key: str, default: Any = None) -> Any:
    if key in src and src[key] not in (None, ""):
        return src[key]
    # nested [supabase] / [admin] tables in secrets.toml are supported too
    section, _, sub = key.lower().partition("_")
    nested = src.get(section)
    if isinstance(nested, dict) or hasattr(nested, "get"):
        for candidate in (sub, sub.upper(), key, key.lower()):
            try:
                val = nested.get(candidate)
            except Exception:
                val = None
            if val not in (None, ""):
                return val
    env = os.environ.get(key)
    return env if env not in (None, "") else default


def _abs(p: str) -> str:
    return p if p == ":memory:" or Path(p).is_absolute() else str(ROOT / p)


@dataclass
class Settings:
    app_env: str = "development"
    data_backend: str = "auto"  # auto | supabase | sqlite
    supabase_url: str = ""
    supabase_key: str = ""
    supabase_bucket: str = "crdp-files"
    sqlite_path: str = str(ROOT / ".local" / "crdp.sqlite3")
    local_storage_dir: str = str(ROOT / ".local" / "storage")
    admin_password_sha256: str = ""
    admin_password: str = ""
    admin_session_timeout_minutes: int = 30
    admin_max_failed_attempts: int = 5
    admin_lockout_minutes: int = 15
    max_upload_mb: float = 10.0
    log_level: str = "INFO"
    org_name: str = "Client Requirements Discovery Portal"
    org_contact: str = ""
    signed_url_ttl_seconds: int = 3600
    # drafts (save & resume): "browser" (localStorage on the client's device, default),
    # "server" (database + private resume link) or "off"
    draft_storage: str = "browser"
    draft_retention_days: int = 30
    # spam protection
    throttle_per_client_per_hour: int = 5
    throttle_global_per_hour: int = 60
    throttle_per_email_per_day: int = 3
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in ("production", "prod")

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_key)

    @property
    def resolved_backend(self) -> str:
        if self.data_backend in ("supabase", "sqlite"):
            return self.data_backend
        return "supabase" if self.supabase_configured else "sqlite"

    @property
    def admin_configured(self) -> bool:
        return bool(self.admin_password_sha256 or self.admin_password)


def load_settings() -> Settings:
    load_dotenv()
    src = _secrets()
    s = Settings()
    s.app_env = str(_get(src, "APP_ENV", s.app_env))
    s.data_backend = str(_get(src, "DATA_BACKEND", s.data_backend)).lower()
    s.supabase_url = str(_get(src, "SUPABASE_URL", "")).strip()
    s.supabase_key = str(
        _get(src, "SUPABASE_SERVICE_ROLE_KEY", "") or _get(src, "SUPABASE_KEY", "")
    ).strip()
    s.supabase_bucket = str(_get(src, "SUPABASE_BUCKET", s.supabase_bucket))
    s.sqlite_path = _abs(str(_get(src, "SQLITE_PATH", s.sqlite_path)))
    s.local_storage_dir = _abs(str(_get(src, "LOCAL_STORAGE_DIR", s.local_storage_dir)))
    s.admin_password_sha256 = str(_get(src, "ADMIN_PASSWORD_SHA256", "")).strip().lower()
    s.admin_password = str(_get(src, "ADMIN_PASSWORD", ""))
    s.admin_session_timeout_minutes = int(_get(src, "ADMIN_SESSION_TIMEOUT_MINUTES", 30))
    s.admin_max_failed_attempts = int(_get(src, "ADMIN_MAX_FAILED_ATTEMPTS", 5))
    s.admin_lockout_minutes = int(_get(src, "ADMIN_LOCKOUT_MINUTES", 15))
    s.max_upload_mb = float(_get(src, "MAX_UPLOAD_MB", 10))
    s.log_level = str(_get(src, "LOG_LEVEL", "INFO")).upper()
    s.org_name = str(_get(src, "ORG_NAME", s.org_name))
    s.org_contact = str(_get(src, "ORG_CONTACT", ""))
    s.signed_url_ttl_seconds = int(_get(src, "SIGNED_URL_TTL_SECONDS", 3600))
    s.draft_storage = str(_get(src, "DRAFT_STORAGE", "browser")).strip().lower()
    if s.draft_storage not in ("browser", "server", "off"):
        s.draft_storage = "browser"
    s.draft_retention_days = int(_get(src, "DRAFT_RETENTION_DAYS", 30))
    s.throttle_per_client_per_hour = int(_get(src, "THROTTLE_PER_CLIENT_PER_HOUR", 5))
    s.throttle_global_per_hour = int(_get(src, "THROTTLE_GLOBAL_PER_HOUR", 60))
    s.throttle_per_email_per_day = int(_get(src, "THROTTLE_PER_EMAIL_PER_DAY", 3))
    return s
