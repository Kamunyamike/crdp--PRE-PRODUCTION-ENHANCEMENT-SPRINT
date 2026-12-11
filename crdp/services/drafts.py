"""Save & resume for in-progress client submissions (Streamlit-free).

The client holds a random resume token (in the page URL). Only its SHA-256 hash is stored, so a
database leak doesn't reveal working resume links. Drafts expire after `retention_days` and are
deleted on submit.

Version safety: a draft records the questionnaire version for each set of answers. If the catalog
has moved to a newer version when the draft is resumed, answers are carried over only for
questions that still exist and whose values are still valid. Everything else is dropped and
reported, so a client never submits an answer to an option that no longer exists.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import secrets
from dataclasses import dataclass, field
from typing import Any, Callable

from ..engine.models import Questionnaire
from ..engine.validation import other_key, validate_question
from ..logging_config import get_logger
from .repository import Repository

log = get_logger("drafts")

TOKEN_PARAM = "resume"
_DATE, _TIME = "__date__", "__time__"


def new_token() -> str:
    return secrets.token_urlsafe(24)  # 192 bits


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def looks_like_token(token: str | None) -> bool:
    return bool(token) and 20 <= len(token) <= 64 and all(c.isalnum() or c in "-_" for c in token)


# ---------------------------------------------------------------------------- encoding
def _is_file_list(v: Any) -> bool:
    return isinstance(v, list) and bool(v) and all(isinstance(x, dict) and "data" in x for x in v)


def encode_answers(answers: dict[str, Any]) -> dict[str, Any]:
    """JSON-safe copy. Dates/times are tagged; uploaded files are NOT kept in drafts."""
    out: dict[str, Any] = {}
    for k, v in answers.items():
        if _is_file_list(v):
            continue
        if isinstance(v, dt.datetime):
            v = v.isoformat()
        elif isinstance(v, dt.date):
            v = {_DATE: v.isoformat()}
        elif isinstance(v, dt.time):
            v = {_TIME: v.strftime("%H:%M")}
        out[k] = v
    return out


def decode_answers(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in (data or {}).items():
        if isinstance(v, dict) and set(v) == {_DATE}:
            v = dt.date.fromisoformat(v[_DATE])
        elif isinstance(v, dict) and set(v) == {_TIME}:
            v = dt.time.fromisoformat(v[_TIME])
        out[k] = v
    return out


# ---------------------------------------------------------------------------- model
@dataclass
class DraftState:
    step: int
    section_idx: int
    project_type: str | None
    draft_id: str
    client: dict[str, Any]
    answers: dict[str, dict[str, Any]]           # questionnaire key → answers
    versions: dict[str, int] = field(default_factory=dict)
    dropped: list[str] = field(default_factory=list)  # filled by migrate()


def migrate_answers(answers: dict[str, Any], saved_version: int | None,
                    current: Questionnaire) -> tuple[dict[str, Any], list[str]]:
    """Carry answers from an older questionnaire version into the current one."""
    if saved_version == current.version:
        return answers, []
    by_id = {q.id: q for q in current.questions()}
    kept: dict[str, Any] = {}
    dropped: list[str] = []
    for key, value in answers.items():
        if key.endswith("__other"):
            continue
        q = by_id.get(key)
        if q is None:
            dropped.append(key)
            continue
        errs = [e for e in validate_question(q, value, answers.get(other_key(key)))
                if e != "This question is required."]
        if errs:
            dropped.append(key)
            continue
        kept[key] = value
        if other_key(key) in answers:
            kept[other_key(key)] = answers[other_key(key)]
    return kept, dropped


class DraftService:
    def __init__(self, repo: Repository, retention_days: int = 30):
        self.repo, self.retention_days = repo, retention_days

    def save(self, token: str, state: DraftState, current_key: str | None = None) -> None:
        expires = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=self.retention_days)
        payload = {
            "step": state.step, "section_idx": state.section_idx, "project_type": state.project_type,
            "draft_id": state.draft_id, "client": encode_answers(state.client),
            "answers": {k: encode_answers(v) for k, v in state.answers.items()},
            "versions": state.versions,
        }
        self.repo.save_draft(token_hash(token), {
            "project_type": state.project_type,
            "questionnaire_key": current_key,
            "questionnaire_version": state.versions.get(current_key) if current_key else None,
            "payload": payload, "expires_at": expires.isoformat(),
        })

    def load(self, token: str,
             current_for_key: Callable[[str], Questionnaire | None] | None = None) -> DraftState | None:
        if not looks_like_token(token):
            return None
        row = self.repo.get_draft(token_hash(token))
        if not row:
            return None
        p = row["payload"]
        state = DraftState(
            step=int(p.get("step", 1)), section_idx=int(p.get("section_idx", 0)),
            project_type=p.get("project_type"), draft_id=p.get("draft_id") or "",
            client=decode_answers(p.get("client", {})),
            answers={k: decode_answers(v) for k, v in (p.get("answers") or {}).items()},
            versions={k: int(v) for k, v in (p.get("versions") or {}).items()},
        )
        if current_for_key:
            for key in list(state.answers):
                current = current_for_key(key)
                if current is None:
                    continue
                state.answers[key], dropped = migrate_answers(state.answers[key], state.versions.get(key), current)
                if dropped:
                    log.info("draft migrated %s v%s→v%s, dropped %s", key, state.versions.get(key),
                             current.version, dropped)
                state.dropped += dropped
                state.versions[key] = current.version
        return state

    def delete(self, token: str) -> None:
        if looks_like_token(token):
            self.repo.delete_draft(token_hash(token))

    def purge_expired(self) -> int:
        try:
            return self.repo.purge_expired_drafts()
        except Exception:
            log.exception("purging expired drafts failed")
            return 0
