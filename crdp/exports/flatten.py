"""Flatten stored submissions into export rows. Exports never read questionnaire YAML — they use
the label/section snapshots stored with each answer, so old submissions always export correctly."""
from __future__ import annotations

import datetime as dt
from typing import Any, Iterable

EXPORT_COLUMNS = [
    "Submission ID",
    "Reference",
    "Business Name",
    "Project Type",
    "Questionnaire",
    "Questionnaire Version",
    "Section",
    "Question ID",
    "Question Label",
    "Answer",
    "Submission Date",
]

CLIENT_SECTION = "Client Information"


def format_ts(value: Any) -> str:
    if not value:
        return ""
    if isinstance(value, dt.datetime):
        d = value
    else:
        try:
            d = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return str(value)
    if d.tzinfo:
        d = d.astimezone(dt.timezone.utc)
        return d.strftime("%Y-%m-%d %H:%M UTC")
    return d.strftime("%Y-%m-%d %H:%M")


def version_label(sub: dict[str, Any]) -> str:
    return f"V{sub.get('questionnaire_version')}"


def submission_rows(sub: dict[str, Any], answers: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    base = {
        "Submission ID": sub.get("id"),
        "Reference": sub.get("reference_code"),
        "Business Name": sub.get("business_name"),
        "Project Type": sub.get("project_type_label") or sub.get("project_type"),
        "Questionnaire": sub.get("questionnaire_key"),
        "Questionnaire Version": version_label(sub),
        "Submission Date": format_ts(sub.get("submitted_at")),
    }
    rows: list[dict[str, Any]] = []
    for rec in sub.get("client_info") or []:
        rows.append({**base, "Section": CLIENT_SECTION, "Question ID": rec.get("question_id"),
                     "Question Label": rec.get("question_label"), "Answer": rec.get("answer_text", "")})
    for rec in sorted(answers, key=lambda r: r.get("position", 0)):
        rows.append({**base, "Section": rec.get("section_title") or rec.get("section_id"),
                     "Question ID": rec.get("question_id"), "Question Label": rec.get("question_label"),
                     "Answer": rec.get("answer_text", "")})
    return [{c: r.get(c, "") for c in EXPORT_COLUMNS} for r in rows]


def many_submission_rows(subs: list[dict[str, Any]], answers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_sub: dict[str, list[dict[str, Any]]] = {}
    for a in answers:
        by_sub.setdefault(str(a["submission_id"]), []).append(a)
    rows: list[dict[str, Any]] = []
    for s in subs:
        rows += submission_rows(s, by_sub.get(str(s["id"]), []))
    return rows


def summary_pairs(sub: dict[str, Any]) -> list[tuple[str, str]]:
    pairs = [
        ("Reference", sub.get("reference_code") or ""),
        ("Business Name", sub.get("business_name") or ""),
        ("Project Type", sub.get("project_type_label") or sub.get("project_type") or ""),
        ("Questionnaire", f"{sub.get('questionnaire_key')} {version_label(sub)}"),
        ("Status", sub.get("status") or ""),
        ("Submission Date", format_ts(sub.get("submitted_at"))),
    ]
    return pairs


def client_pairs(sub: dict[str, Any]) -> list[tuple[str, str]]:
    return [(r.get("question_label", ""), r.get("answer_text", "")) for r in (sub.get("client_info") or [])]
