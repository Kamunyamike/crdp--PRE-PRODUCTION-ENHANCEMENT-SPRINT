"""Persistence layer.

`Repository` is the contract. Two implementations:
  * `SupabaseRepository` — production (Postgres + Storage)
  * `SQLiteRepository`   — local development and tests, zero setup

The rest of the app only sees `Repository`.
"""
from __future__ import annotations

import abc
import datetime as dt
import json
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from ..engine.models import Questionnaire
from ..logging_config import get_logger

log = get_logger("repository")


class RepositoryError(RuntimeError):
    pass


class StatusConflict(RepositoryError):
    pass


@dataclass
class SubmissionFilters:
    project_types: list[str] | None = None
    statuses: list[str] | None = None
    search: str = ""
    date_from: dt.date | None = None
    date_to: dt.date | None = None
    limit: int = 500


def utcnow_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


class Repository(abc.ABC):
    backend_name = "abstract"

    # questionnaire definitions
    @abc.abstractmethod
    def upsert_definition(self, qn: Questionnaire) -> dict[str, Any]: ...
    @abc.abstractmethod
    def get_definition(self, definition_id: str) -> dict[str, Any] | None: ...

    # submissions
    @abc.abstractmethod
    def create_submission(self, payload: dict[str, Any]) -> dict[str, Any]: ...
    @abc.abstractmethod
    def get_submission(self, submission_id: str) -> dict[str, Any] | None: ...
    @abc.abstractmethod
    def list_submissions(self, filters: SubmissionFilters | None = None) -> list[dict[str, Any]]: ...
    @abc.abstractmethod
    def get_answers(self, submission_ids: Iterable[str]) -> list[dict[str, Any]]: ...

    # files & reports
    @abc.abstractmethod
    def add_uploaded_file(self, record: dict[str, Any]) -> dict[str, Any]: ...
    @abc.abstractmethod
    def list_uploaded_files(self, submission_id: str) -> list[dict[str, Any]]: ...
    @abc.abstractmethod
    def add_generated_report(self, record: dict[str, Any]) -> dict[str, Any]: ...
    @abc.abstractmethod
    def list_generated_reports(self, submission_id: str) -> list[dict[str, Any]]: ...

    # workflow
    @abc.abstractmethod
    def change_status(
        self, submission_id: str, expected_from: str | None, to: str, note: str, actor: str
    ) -> dict[str, Any]: ...
    @abc.abstractmethod
    def status_history(self, submission_id: str) -> list[dict[str, Any]]: ...

    # audit
    @abc.abstractmethod
    def log_audit(
        self, event_type: str, entity_type: str | None, entity_id: str | None,
        actor: str | None, payload: dict[str, Any] | None = None,
    ) -> None: ...
    @abc.abstractmethod
    def list_audit(self, entity_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]: ...

    # drafts (save & resume). Keyed by sha256(resume token); the raw token is never stored.
    @abc.abstractmethod
    def save_draft(self, token_hash: str, record: dict[str, Any]) -> None: ...
    @abc.abstractmethod
    def get_draft(self, token_hash: str) -> dict[str, Any] | None: ...
    @abc.abstractmethod
    def delete_draft(self, token_hash: str) -> None: ...
    @abc.abstractmethod
    def purge_expired_drafts(self) -> int: ...

    # spam protection
    @abc.abstractmethod
    def count_recent_submissions(self, contact_email: str, since: dt.datetime) -> int: ...

    # storage
    @abc.abstractmethod
    def upload(self, path: str, data: bytes, content_type: str | None = None) -> str: ...
    @abc.abstractmethod
    def download(self, path: str) -> bytes: ...
    def signed_url(self, path: str, ttl_seconds: int = 3600) -> str | None:
        return None

    def health(self) -> tuple[bool, str]:
        return True, "ok"

    def get_answers_for(self, submission_id: str) -> list[dict[str, Any]]:
        return self.get_answers([submission_id])


# =============================================================================== SQLite
_SQLITE_SCHEMA = """
create table if not exists questionnaire_definitions (
  id text primary key, questionnaire_key text not null, version integer not null,
  title text not null, project_type text, definition text not null, checksum text not null,
  source_file text, created_at text not null, unique (questionnaire_key, version));
create table if not exists submissions (
  id text primary key, reference_code text not null unique, idempotency_key text not null unique,
  project_type text not null, project_type_label text, questionnaire_key text not null,
  questionnaire_version integer not null, definition_id text, client_definition_id text,
  client_info text not null default '[]', business_name text, contact_person text,
  contact_email text, contact_phone text, status text not null default 'New', session_id text,
  submitted_at text not null, updated_at text not null, metadata text not null default '{}');
create table if not exists submission_answers (
  id integer primary key autoincrement, submission_id text not null references submissions(id) on delete cascade,
  question_id text not null, question_label text not null, question_type text not null,
  section_id text, section_title text, position integer not null default 0,
  answer_value text, answer_text text, details text not null default '{}', created_at text not null,
  unique (submission_id, question_id));
create table if not exists uploaded_files (
  id text primary key, submission_id text not null references submissions(id) on delete cascade,
  question_id text, original_name text not null, storage_path text not null unique,
  content_type text, size_bytes integer, uploaded_at text not null);
create table if not exists generated_reports (
  id text primary key, submission_id text references submissions(id) on delete cascade,
  report_type text not null, file_name text not null, storage_path text, size_bytes integer,
  generated_by text, metadata text not null default '{}', generated_at text not null);
create table if not exists submission_status_history (
  id integer primary key autoincrement, submission_id text not null references submissions(id) on delete cascade,
  from_status text, to_status text not null, note text, changed_by text, changed_at text not null);
create table if not exists audit_logs (
  id integer primary key autoincrement, event_type text not null, entity_type text, entity_id text,
  actor text, payload text not null default '{}', created_at text not null);
create table if not exists submission_drafts (
  id text primary key, token_hash text not null unique, project_type text, questionnaire_key text,
  questionnaire_version integer, payload text not null, created_at text not null,
  updated_at text not null, expires_at text not null);
"""

_JSON_COLS = {"definition", "client_info", "metadata", "answer_value", "details", "payload"}


class SQLiteRepository(Repository):
    backend_name = "sqlite"

    def __init__(self, db_path: str, storage_dir: str):
        self.db_path = db_path
        self.storage_dir = Path(storage_dir)
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("pragma foreign_keys = on")
        self._conn.executescript(_SQLITE_SCHEMA)

    # -- helpers -------------------------------------------------------------------
    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        d = dict(row)
        for k in _JSON_COLS & d.keys():
            if isinstance(d[k], str):
                try:
                    d[k] = json.loads(d[k])
                except json.JSONDecodeError:
                    pass
        return d

    def _rows(self, cur) -> list[dict[str, Any]]:
        return [self._row(r) for r in cur.fetchall()]  # type: ignore[misc]

    @staticmethod
    def _j(v: Any) -> str:
        return json.dumps(v, ensure_ascii=False, default=str)

    # -- definitions ---------------------------------------------------------------
    def upsert_definition(self, qn: Questionnaire) -> dict[str, Any]:
        with self._lock:
            cur = self._conn.execute(
                "select * from questionnaire_definitions where questionnaire_key=? and version=?",
                (qn.key, qn.version),
            )
            existing = self._row(cur.fetchone())
            if existing:
                return existing
            rec = {
                "id": str(uuid.uuid4()), "questionnaire_key": qn.key, "version": qn.version,
                "title": qn.title, "project_type": qn.project_type, "definition": self._j(qn.raw),
                "checksum": qn.checksum, "source_file": qn.source_file, "created_at": utcnow_iso(),
            }
            self._conn.execute(
                f"insert into questionnaire_definitions ({','.join(rec)}) values ({','.join('?' * len(rec))})",
                tuple(rec.values()),
            )
            self._conn.commit()
            rec["definition"] = qn.raw
            return rec

    def get_definition(self, definition_id: str) -> dict[str, Any] | None:
        cur = self._conn.execute("select * from questionnaire_definitions where id=?", (definition_id,))
        return self._row(cur.fetchone())

    # -- submissions ---------------------------------------------------------------
    def create_submission(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            cur = self._conn.execute(
                "select * from submissions where idempotency_key=?", (payload["idempotency_key"],)
            )
            existing = self._row(cur.fetchone())
            if existing:
                return {**existing, "duplicate": True}
            now = utcnow_iso()
            sub = {
                "id": payload.get("id") or str(uuid.uuid4()),
                "reference_code": payload["reference_code"],
                "idempotency_key": payload["idempotency_key"],
                "project_type": payload["project_type"],
                "project_type_label": payload.get("project_type_label"),
                "questionnaire_key": payload["questionnaire_key"],
                "questionnaire_version": int(payload["questionnaire_version"]),
                "definition_id": payload.get("definition_id"),
                "client_definition_id": payload.get("client_definition_id"),
                "client_info": self._j(payload.get("client_info", [])),
                "business_name": payload.get("business_name"),
                "contact_person": payload.get("contact_person"),
                "contact_email": payload.get("contact_email"),
                "contact_phone": payload.get("contact_phone"),
                "status": payload.get("status", "New"),
                "session_id": payload.get("session_id"),
                "submitted_at": payload.get("submitted_at") or now,
                "updated_at": now,
                "metadata": self._j(payload.get("metadata", {})),
            }
            try:
                self._conn.execute("begin")
                self._conn.execute(
                    f"insert into submissions ({','.join(sub)}) values ({','.join('?' * len(sub))})",
                    tuple(sub.values()),
                )
                for a in payload.get("answers", []):
                    self._conn.execute(
                        """insert into submission_answers (submission_id, question_id, question_label,
                           question_type, section_id, section_title, position, answer_value,
                           answer_text, details, created_at) values (?,?,?,?,?,?,?,?,?,?,?)""",
                        (sub["id"], a["question_id"], a["question_label"], a["question_type"],
                         a.get("section_id"), a.get("section_title"), a.get("position", 0),
                         self._j(a.get("answer_value")), a.get("answer_text"),
                         self._j(a.get("details", {})), now),
                    )
                self._conn.execute(
                    """insert into submission_status_history (submission_id, from_status, to_status,
                       note, changed_by, changed_at) values (?,?,?,?,?,?)""",
                    (sub["id"], None, sub["status"], "Submission received", payload.get("actor", "client"), now),
                )
                self._conn.commit()
            except Exception as exc:
                self._conn.rollback()
                raise RepositoryError(f"Could not save submission: {exc}") from exc
            return {**self.get_submission(sub["id"]), "duplicate": False}  # type: ignore[arg-type]

    def get_submission(self, submission_id: str) -> dict[str, Any] | None:
        cur = self._conn.execute("select * from submissions where id=?", (submission_id,))
        return self._row(cur.fetchone())

    def list_submissions(self, filters: SubmissionFilters | None = None) -> list[dict[str, Any]]:
        f = filters or SubmissionFilters()
        sql, args = "select * from submissions where 1=1", []
        if f.project_types:
            sql += f" and project_type in ({','.join('?' * len(f.project_types))})"
            args += f.project_types
        if f.statuses:
            sql += f" and status in ({','.join('?' * len(f.statuses))})"
            args += f.statuses
        if f.search.strip():
            t = f"%{f.search.strip().lower()}%"
            sql += (" and (lower(business_name) like ? or lower(contact_person) like ?"
                    " or lower(contact_email) like ? or lower(reference_code) like ?)")
            args += [t, t, t, t]
        if f.date_from:
            sql += " and submitted_at >= ?"
            args.append(f.date_from.isoformat())
        if f.date_to:
            sql += " and submitted_at < ?"
            args.append((f.date_to + dt.timedelta(days=1)).isoformat())
        sql += " order by submitted_at desc limit ?"
        args.append(f.limit)
        return self._rows(self._conn.execute(sql, args))

    def get_answers(self, submission_ids: Iterable[str]) -> list[dict[str, Any]]:
        ids = list(submission_ids)
        if not ids:
            return []
        cur = self._conn.execute(
            f"select * from submission_answers where submission_id in ({','.join('?' * len(ids))})"
            " order by submission_id, position",
            ids,
        )
        return self._rows(cur)

    # -- files & reports -----------------------------------------------------------
    def add_uploaded_file(self, record: dict[str, Any]) -> dict[str, Any]:
        rec = {"id": str(uuid.uuid4()), "uploaded_at": utcnow_iso(), **record}
        with self._lock:
            self._conn.execute(
                f"insert or replace into uploaded_files ({','.join(rec)}) values ({','.join('?' * len(rec))})",
                tuple(rec.values()),
            )
            self._conn.commit()
        return rec

    def list_uploaded_files(self, submission_id: str) -> list[dict[str, Any]]:
        return self._rows(self._conn.execute(
            "select * from uploaded_files where submission_id=? order by uploaded_at", (submission_id,)))

    def add_generated_report(self, record: dict[str, Any]) -> dict[str, Any]:
        rec = {"id": str(uuid.uuid4()), "generated_at": utcnow_iso(), **record}
        rec["metadata"] = self._j(rec.get("metadata", {}))
        with self._lock:
            self._conn.execute(
                f"insert into generated_reports ({','.join(rec)}) values ({','.join('?' * len(rec))})",
                tuple(rec.values()),
            )
            self._conn.commit()
        return rec

    def list_generated_reports(self, submission_id: str) -> list[dict[str, Any]]:
        return self._rows(self._conn.execute(
            "select * from generated_reports where submission_id=? order by generated_at desc",
            (submission_id,)))

    # -- workflow ------------------------------------------------------------------
    def change_status(self, submission_id, expected_from, to, note, actor):
        with self._lock:
            row = self.get_submission(submission_id)
            if not row:
                raise RepositoryError(f"Submission {submission_id} not found")
            if expected_from is not None and row["status"] != expected_from:
                raise StatusConflict(f"Status is now '{row['status']}'")
            now = utcnow_iso()
            self._conn.execute("update submissions set status=?, updated_at=? where id=?", (to, now, submission_id))
            self._conn.execute(
                """insert into submission_status_history (submission_id, from_status, to_status, note,
                   changed_by, changed_at) values (?,?,?,?,?,?)""",
                (submission_id, row["status"], to, note, actor, now),
            )
            self._conn.commit()
            return self.get_submission(submission_id)

    def status_history(self, submission_id: str) -> list[dict[str, Any]]:
        return self._rows(self._conn.execute(
            "select * from submission_status_history where submission_id=? order by changed_at, id",
            (submission_id,)))

    # -- audit ---------------------------------------------------------------------
    def log_audit(self, event_type, entity_type, entity_id, actor, payload=None):
        with self._lock:
            self._conn.execute(
                "insert into audit_logs (event_type, entity_type, entity_id, actor, payload, created_at)"
                " values (?,?,?,?,?,?)",
                (event_type, entity_type, entity_id, actor, self._j(payload or {}), utcnow_iso()),
            )
            self._conn.commit()

    def list_audit(self, entity_id=None, limit=200):
        if entity_id:
            cur = self._conn.execute(
                "select * from audit_logs where entity_id=? order by id desc limit ?", (entity_id, limit))
        else:
            cur = self._conn.execute("select * from audit_logs order by id desc limit ?", (limit,))
        return self._rows(cur)

    # -- drafts --------------------------------------------------------------------
    def save_draft(self, token_hash, record):
        now = utcnow_iso()
        with self._lock:
            existing = self._conn.execute("select id from submission_drafts where token_hash=?",
                                          (token_hash,)).fetchone()
            vals = (record.get("project_type"), record.get("questionnaire_key"),
                    record.get("questionnaire_version"), self._j(record["payload"]), now, record["expires_at"])
            if existing:
                self._conn.execute(
                    """update submission_drafts set project_type=?, questionnaire_key=?, questionnaire_version=?,
                       payload=?, updated_at=?, expires_at=? where token_hash=?""", (*vals, token_hash))
            else:
                self._conn.execute(
                    """insert into submission_drafts (project_type, questionnaire_key, questionnaire_version,
                       payload, updated_at, expires_at, id, token_hash, created_at) values (?,?,?,?,?,?,?,?,?)""",
                    (*vals, str(uuid.uuid4()), token_hash, now))

    def get_draft(self, token_hash):
        row = self._row(self._conn.execute(
            "select * from submission_drafts where token_hash=? and expires_at > ?",
            (token_hash, utcnow_iso())).fetchone())
        return row

    def delete_draft(self, token_hash):
        with self._lock:
            self._conn.execute("delete from submission_drafts where token_hash=?", (token_hash,))

    def purge_expired_drafts(self):
        with self._lock:
            return self._conn.execute("delete from submission_drafts where expires_at <= ?",
                                      (utcnow_iso(),)).rowcount

    def count_recent_submissions(self, contact_email, since):
        return self._conn.execute(
            "select count(*) from submissions where lower(contact_email)=lower(?) and submitted_at >= ?",
            (contact_email, since.isoformat())).fetchone()[0]

    # -- storage -------------------------------------------------------------------
    def _path(self, path: str) -> Path:
        p = (self.storage_dir / path).resolve()
        if self.storage_dir.resolve() not in p.parents:
            raise RepositoryError("Invalid storage path")
        return p

    def upload(self, path, data, content_type=None):
        p = self._path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return path

    def download(self, path):
        return self._path(path).read_bytes()


# =============================================================================== Supabase
class SupabaseRepository(Repository):
    backend_name = "supabase"

    PAGE_SIZE = 1000  # Supabase/PostgREST default max-rows; larger requests are silently capped

    def __init__(self, url: str, key: str, bucket: str, client: Any = None):
        if client is None:
            from supabase import create_client  # imported lazily so tests don't need network

            client = create_client(url, key)
        self.client = client
        self.bucket = bucket

    def _fetch_all(self, build_query, limit: int | None = None) -> list[dict[str, Any]]:
        """Page through results with .range() so no query is truncated at the server's max-rows
        (audit finding DB-01). `build_query` must return a fresh, *ordered* query each call."""
        rows: list[dict[str, Any]] = []
        start = 0
        while limit is None or len(rows) < limit:
            size = self.PAGE_SIZE if limit is None else min(self.PAGE_SIZE, limit - len(rows))
            page = self._data(build_query().range(start, start + size - 1).execute()) or []
            rows += page
            if len(page) < size:
                break
            start += size
        return rows

    def _t(self, name: str):
        return self.client.table(name)

    @staticmethod
    def _data(resp) -> Any:
        return getattr(resp, "data", resp)

    # -- definitions ---------------------------------------------------------------
    def upsert_definition(self, qn: Questionnaire) -> dict[str, Any]:
        found = self._data(
            self._t("questionnaire_definitions").select("*")
            .eq("questionnaire_key", qn.key).eq("version", qn.version).limit(1).execute()
        )
        if found:
            return found[0]
        rec = {
            "questionnaire_key": qn.key, "version": qn.version, "title": qn.title,
            "project_type": qn.project_type, "definition": qn.raw, "checksum": qn.checksum,
            "source_file": qn.source_file,
        }
        try:
            return self._data(self._t("questionnaire_definitions").insert(rec).execute())[0]
        except Exception:
            # lost a race with another session inserting the same version
            return self._data(
                self._t("questionnaire_definitions").select("*")
                .eq("questionnaire_key", qn.key).eq("version", qn.version).limit(1).execute()
            )[0]

    def get_definition(self, definition_id):
        rows = self._data(self._t("questionnaire_definitions").select("*").eq("id", definition_id).execute())
        return rows[0] if rows else None

    # -- submissions ---------------------------------------------------------------
    def create_submission(self, payload):
        try:
            return self._data(self.client.rpc("crdp_create_submission", {"payload": payload}).execute())
        except Exception as exc:
            raise RepositoryError(f"Could not save submission: {exc}") from exc

    def get_submission(self, submission_id):
        rows = self._data(self._t("submissions").select("*").eq("id", submission_id).execute())
        return rows[0] if rows else None

    def list_submissions(self, filters=None):
        f = filters or SubmissionFilters()
        return self._fetch_all(lambda: self._submissions_query(f), limit=f.limit)

    def _submissions_query(self, f: SubmissionFilters):
        q = self._t("submissions").select("*")
        if f.project_types:
            q = q.in_("project_type", f.project_types)
        if f.statuses:
            q = q.in_("status", f.statuses)
        if f.search.strip():
            # strip PostgREST filter metacharacters before building the or() expression
            t = "".join(ch for ch in f.search.strip() if ch not in ",()*%\\:\"'")[:100]
            if t:
                q = q.or_(
                    f"business_name.ilike.*{t}*,contact_person.ilike.*{t}*,"
                    f"contact_email.ilike.*{t}*,reference_code.ilike.*{t}*"
                )
        if f.date_from:
            q = q.gte("submitted_at", f.date_from.isoformat())
        if f.date_to:
            q = q.lt("submitted_at", (f.date_to + dt.timedelta(days=1)).isoformat())
        return q.order("submitted_at", desc=True).order("id")

    def get_answers(self, submission_ids):
        ids = list(submission_ids)
        out: list[dict[str, Any]] = []
        for i in range(0, len(ids), 100):  # keep URLs short
            chunk = ids[i:i + 100]
            out += self._fetch_all(
                lambda chunk=chunk: self._t("submission_answers").select("*").in_("submission_id", chunk)
                .order("submission_id").order("position").order("id")
            )
        return out

    # -- files & reports -----------------------------------------------------------
    def add_uploaded_file(self, record):
        return self._data(self._t("uploaded_files").upsert(record, on_conflict="storage_path").execute())[0]

    def list_uploaded_files(self, submission_id):
        return self._data(self._t("uploaded_files").select("*").eq("submission_id", submission_id)
                          .order("uploaded_at").execute())

    def add_generated_report(self, record):
        return self._data(self._t("generated_reports").insert(record).execute())[0]

    def list_generated_reports(self, submission_id):
        return self._data(self._t("generated_reports").select("*").eq("submission_id", submission_id)
                          .order("generated_at", desc=True).execute())

    # -- workflow ------------------------------------------------------------------
    def change_status(self, submission_id, expected_from, to, note, actor):
        try:
            return self._data(self.client.rpc("crdp_change_status", {
                "p_submission_id": submission_id, "p_expected_from": expected_from,
                "p_to": to, "p_note": note, "p_actor": actor,
            }).execute())
        except Exception as exc:
            if "STATUS_CONFLICT" in str(exc):
                raise StatusConflict(str(exc)) from exc
            raise RepositoryError(str(exc)) from exc

    def status_history(self, submission_id):
        return self._data(self._t("submission_status_history").select("*")
                          .eq("submission_id", submission_id).order("changed_at").execute())

    # -- audit ---------------------------------------------------------------------
    def log_audit(self, event_type, entity_type, entity_id, actor, payload=None):
        try:
            self._t("audit_logs").insert({
                "event_type": event_type, "entity_type": entity_type, "entity_id": entity_id,
                "actor": actor, "payload": json.loads(json.dumps(payload or {}, default=str)),
            }).execute()
        except Exception:  # audit must never break the user flow
            log.exception("audit log write failed: %s", event_type)

    def list_audit(self, entity_id=None, limit=200):
        q = self._t("audit_logs").select("*")
        if entity_id:
            q = q.eq("entity_id", entity_id)
        return self._data(q.order("id", desc=True).limit(limit).execute())

    # -- drafts --------------------------------------------------------------------
    def save_draft(self, token_hash, record):
        row = {"token_hash": token_hash, "project_type": record.get("project_type"),
               "questionnaire_key": record.get("questionnaire_key"),
               "questionnaire_version": record.get("questionnaire_version"),
               "payload": record["payload"], "expires_at": record["expires_at"], "updated_at": utcnow_iso()}
        self._t("submission_drafts").upsert(row, on_conflict="token_hash").execute()

    def get_draft(self, token_hash):
        rows = self._data(self._t("submission_drafts").select("*").eq("token_hash", token_hash)
                          .gt("expires_at", utcnow_iso()).limit(1).execute())
        return rows[0] if rows else None

    def delete_draft(self, token_hash):
        self._t("submission_drafts").delete().eq("token_hash", token_hash).execute()

    def purge_expired_drafts(self):
        rows = self._data(self._t("submission_drafts").delete().lte("expires_at", utcnow_iso()).execute())
        return len(rows or [])

    def count_recent_submissions(self, contact_email, since):
        resp = (self._t("submissions").select("id", count="exact").eq("contact_email", contact_email.lower())
                .gte("submitted_at", since.isoformat()).limit(1).execute())
        return int(getattr(resp, "count", None) or len(self._data(resp) or []))

    # -- storage -------------------------------------------------------------------
    def upload(self, path, data, content_type=None):
        self.client.storage.from_(self.bucket).upload(
            path, data, {"content-type": content_type or "application/octet-stream", "upsert": "true"}
        )
        return path

    def download(self, path):
        return self.client.storage.from_(self.bucket).download(path)

    def signed_url(self, path, ttl_seconds=3600):
        try:
            res = self.client.storage.from_(self.bucket).create_signed_url(path, ttl_seconds)
            if isinstance(res, dict):
                return res.get("signedURL") or res.get("signedUrl") or res.get("signed_url")
            return getattr(res, "signed_url", None)
        except Exception:
            log.exception("signed url failed for %s", path)
            return None

    def health(self):
        try:
            self._t("submissions").select("id").limit(1).execute()
            return True, "Supabase reachable"
        except Exception as exc:
            return False, f"Supabase error: {exc}"


def build_repository(settings) -> Repository:
    backend = settings.resolved_backend
    if backend == "supabase":
        if not settings.supabase_configured:
            raise RepositoryError("DATA_BACKEND=supabase but SUPABASE_URL / key are missing")
        log.info("Using Supabase backend")
        return SupabaseRepository(settings.supabase_url, settings.supabase_key, settings.supabase_bucket)
    if settings.is_production:
        raise RepositoryError(
            "Production requires Supabase. Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in Streamlit Secrets."
        )
    log.warning("Using local SQLite backend at %s (development only)", settings.sqlite_path)
    return SQLiteRepository(settings.sqlite_path, settings.local_storage_dir)
