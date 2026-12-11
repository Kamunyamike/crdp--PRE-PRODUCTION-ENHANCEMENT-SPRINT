"""Submission orchestration: validate → snapshot definitions → upload files → atomic insert →
generate reports → audit → publish event."""
from __future__ import annotations

import datetime as dt
import mimetypes
import re
import secrets
import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import Any

from .. import exports
from ..engine import (
    Questionnaire,
    build_answer_records,
    external_context,
    validate_questionnaire,
)
from ..engine.models import ProjectType
from ..engine.registry import type_for
from ..logging_config import get_logger
from .events import REPORT_GENERATED, SUBMISSION_CREATED, EventBus
from .repository import Repository

log = get_logger("submission")

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_REF_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I


class SpamRejected(RuntimeError):
    """Honeypot triggered. The submission is not stored."""


class SubmissionThrottled(RuntimeError):
    def __init__(self, retry_after_seconds: float, reason: str):
        super().__init__(reason)
        self.retry_after_seconds, self.reason = max(60.0, retry_after_seconds), reason


class SubmissionValidationError(ValueError):
    def __init__(self, errors: dict[str, Any]):
        super().__init__("Submission has validation errors")
        self.errors = errors


@dataclass
class GeneratedReport:
    report_type: str
    file_name: str
    data: bytes
    storage_path: str | None = None


@dataclass
class SubmitResult:
    submission: dict[str, Any]
    reports: dict[str, GeneratedReport] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    duplicate: bool = False


@dataclass
class DraftSubmission:
    """Everything the UI collected. `draft_id` is stable for the session so retries are idempotent."""

    draft_id: str
    session_id: str
    project_type: ProjectType
    client_qn: Questionnaire
    client_answers: dict[str, Any]
    questionnaire: Questionnaire
    answers: dict[str, Any]
    honeypot: str = ""        # hidden field; humans leave it empty
    client_key: str = ""      # hashed client identifier for throttling (IP if available)


# ---------------------------------------------------------------------------- helpers
def sanitize(value: Any) -> Any:
    if isinstance(value, str):
        return _CONTROL.sub("", unicodedata.normalize("NFC", value)).strip()
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    if isinstance(value, dict):
        return {sanitize(k) if isinstance(k, str) else k: sanitize(v) for k, v in value.items()}
    return value


def safe_filename(name: str, max_len: int = 80) -> str:
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "file"
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    stem = stem[: max_len - len(ext) - 1]
    return f"{stem}.{ext}" if ext else stem


def slug(text: str, max_len: int = 40) -> str:
    return safe_filename(text or "client", max_len).replace(".", "_")


def new_reference(now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now(dt.timezone.utc)
    rand = "".join(secrets.choice(_REF_ALPHABET) for _ in range(5))
    return f"CRDP-{now:%y%m%d}-{rand}"


def _currency_context(client_answers: dict[str, Any]) -> dict[str, Any]:
    ctx = external_context(client_answers)
    cur = client_answers.get("primary_currency")
    if cur == "Other":
        cur = (client_answers.get("primary_currency__other") or "").strip() or None
    ctx["client.primary_currency"] = cur
    return ctx


# ---------------------------------------------------------------------------- service
class SubmissionService:
    def __init__(self, repo: Repository, bus: EventBus, settings, throttle=None):
        self.repo, self.bus, self.settings, self.throttle = repo, bus, settings, throttle

    # -- spam protection -------------------------------------------------------------
    def _spam_checks(self, draft: DraftSubmission) -> None:
        if (draft.honeypot or "").strip():
            self.repo.log_audit("spam.honeypot", "submission", None, "client",
                                {"client": draft.client_key, "project_type": draft.project_type.key})
            log.warning("honeypot triggered (client %s)", draft.client_key)
            raise SpamRejected("Submission rejected by spam protection.")
        if self.throttle is not None:
            wait = self.throttle.retry_after(draft.client_key)
            if wait > 0:
                self.repo.log_audit("spam.throttled", "submission", None, "client",
                                    {"client": draft.client_key, "scope": "client_or_global"})
                raise SubmissionThrottled(wait, "Too many submissions from this connection recently.")
        limit = int(getattr(self.settings, "throttle_per_email_per_day", 0) or 0)
        email = str(draft.client_answers.get("email") or "").strip().lower()
        if limit > 0 and email:
            since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)
            if self.repo.count_recent_submissions(email, since) >= limit:
                self.repo.log_audit("spam.throttled", "submission", None, "client",
                                    {"client": draft.client_key, "scope": "email"})
                raise SubmissionThrottled(3600, "Too many submissions for this email address today.")

    # -- validation ------------------------------------------------------------------
    def validate(self, draft: DraftSubmission) -> dict[str, Any]:
        errors: dict[str, Any] = {}
        c_err = validate_questionnaire(draft.client_qn, draft.client_answers)
        if c_err:
            errors["client"] = c_err
        q_err = validate_questionnaire(draft.questionnaire, draft.answers, external_context(draft.client_answers))
        if q_err:
            errors["questionnaire"] = q_err
        return errors

    # -- main entry ------------------------------------------------------------------
    def submit(self, draft: DraftSubmission) -> SubmitResult:
        submission_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"crdp:{draft.draft_id}"))
        already_saved = self.repo.get_submission(submission_id) is not None
        if not already_saved:  # a retry of a saved submission is never treated as spam
            self._spam_checks(draft)

        errors = self.validate(draft)
        if errors:
            raise SubmissionValidationError(errors)

        ext = external_context(draft.client_answers)
        display_ctx = _currency_context(draft.client_answers)

        # 1. snapshot questionnaire versions (immutable)
        q_def = self.repo.upsert_definition(draft.questionnaire)
        c_def = self.repo.upsert_definition(draft.client_qn)
        for qn, d in ((draft.questionnaire, q_def), (draft.client_qn, c_def)):
            if d.get("checksum") and d["checksum"] != qn.checksum:
                log.warning("Questionnaire %s v%s changed without a version bump (stored checksum differs). "
                            "Bump `version` in %s.", qn.key, qn.version, qn.source_file)

        # 2. answer records with label/section snapshots
        client_records = build_answer_records(draft.client_qn, draft.client_answers)
        records = build_answer_records(draft.questionnaire, draft.answers, ext, display_ctx)

        # 3. upload files first, so no stored answer ever points at a missing file
        file_rows: list[dict[str, Any]] = []
        for rec in records:
            q = draft.questionnaire.question(rec.question_id)
            if q.effective_type != "file_upload":
                continue
            stored = []
            for i, f in enumerate(draft.answers.get(q.id) or []):
                fname = safe_filename(str(f.get("name", "file")))
                path = f"submissions/{submission_id}/uploads/{q.id}/{i + 1:02d}_{fname}"
                ctype = f.get("type") or mimetypes.guess_type(fname)[0] or "application/octet-stream"
                self.repo.upload(path, f["data"], ctype)
                stored.append({"name": f.get("name"), "size": f.get("size"), "type": ctype, "storage_path": path})
                file_rows.append({"submission_id": submission_id, "question_id": q.id,
                                  "original_name": str(f.get("name"))[:255], "storage_path": path,
                                  "content_type": ctype, "size_bytes": int(f.get("size") or 0)})
            rec.answer_value = stored
            rec.answer_text = type_for(q).format(q, stored)

        # 4. atomic insert
        by_map = {q.maps_to: draft.client_answers.get(q.id) for q in draft.client_qn.questions() if q.maps_to}
        payload = sanitize({
            "id": submission_id,
            "idempotency_key": draft.draft_id,
            "reference_code": new_reference(),
            "project_type": draft.project_type.key,
            "project_type_label": draft.project_type.label,
            "questionnaire_key": draft.questionnaire.key,
            "questionnaire_version": draft.questionnaire.version,
            "definition_id": q_def.get("id"),
            "client_definition_id": c_def.get("id"),
            "client_info": [r.to_dict() for r in client_records],
            "business_name": by_map.get("business_name"),
            "contact_person": by_map.get("contact_person"),
            "contact_email": (by_map.get("contact_email") or "").lower() or None,
            "contact_phone": by_map.get("contact_phone"),
            "status": "New",
            "session_id": draft.session_id,
            "submitted_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "metadata": {"questionnaire_checksum": draft.questionnaire.checksum,
                         "fallback_questionnaire": not draft.project_type.dedicated},
            "answers": [r.to_dict() for r in records],
            "actor": "client",
        })
        sub = self.repo.create_submission(payload)
        duplicate = bool(sub.pop("duplicate", False))
        result = SubmitResult(submission=sub, duplicate=duplicate)
        if duplicate:
            log.info("Duplicate submit for draft %s → returning %s", draft.draft_id, sub.get("reference_code"))

        if not duplicate:
            for row in file_rows:
                try:
                    self.repo.add_uploaded_file(row)
                except Exception:
                    log.exception("uploaded_files insert failed for %s", row["storage_path"])
                    result.warnings.append(f"File record for {row['original_name']} could not be saved.")
            self.repo.log_audit("submission.created", "submission", sub["id"], "client",
                                {"reference": sub.get("reference_code"), "project_type": draft.project_type.key,
                                 "questionnaire": f"{draft.questionnaire.key}@v{draft.questionnaire.version}",
                                 "answers": len(records), "files": len(file_rows)})
            log.info("Submission %s created (%s answers, %s files)", sub.get("reference_code"),
                     len(records), len(file_rows))
            if self.throttle is not None:
                self.throttle.record(draft.client_key)

        # 5. reports — failures here never lose the submission
        try:
            result.reports = self.generate_reports(sub, actor="system", store=not duplicate)
        except Exception:
            log.exception("report generation failed for %s", sub.get("reference_code"))
            result.warnings.append("Reports could not be generated right now; our team will still receive your answers.")

        if not duplicate:
            self.bus.publish(SUBMISSION_CREATED, {"submission": sub})
        return result

    # -- reports ---------------------------------------------------------------------
    def generate_reports(self, sub: dict[str, Any], actor: str, store: bool = True,
                         types: tuple[str, ...] = ("pdf", "csv", "xlsx")) -> dict[str, GeneratedReport]:
        answers = self.repo.get_answers_for(sub["id"])
        base = f"{sub.get('reference_code')}_{slug(sub.get('business_name') or 'client')}"
        builders = {
            "pdf": lambda: exports.submission_pdf(sub, answers, self.settings.org_name, self.settings.org_contact),
            "csv": lambda: exports.submission_csv(sub, answers),
            "xlsx": lambda: exports.submission_excel(sub, answers),
        }
        out: dict[str, GeneratedReport] = {}
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")
        for t in types:
            data = builders[t]()
            rep = GeneratedReport(t, f"{base}.{t}", data)
            if store:
                path = f"submissions/{sub['id']}/reports/{stamp}_{rep.file_name}"
                try:
                    self.repo.upload(path, data, exports.CONTENT_TYPES[t])
                    rep.storage_path = path
                    self.repo.add_generated_report({
                        "submission_id": sub["id"], "report_type": t, "file_name": rep.file_name,
                        "storage_path": path, "size_bytes": len(data), "generated_by": actor,
                        "metadata": {"questionnaire_version": sub.get("questionnaire_version")},
                    })
                    self.bus.publish(REPORT_GENERATED, {"submission_id": sub["id"], "type": t, "path": path})
                except Exception:
                    log.exception("storing %s report failed for %s", t, sub.get("reference_code"))
            out[t] = rep
        return out
