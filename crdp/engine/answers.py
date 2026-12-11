"""Turn in-session answers into storable answer records (with label/section snapshots)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .models import Questionnaire
from .registry import type_for
from .validation import effective_answers, other_key


@dataclass
class AnswerRecord:
    question_id: str
    question_label: str
    question_type: str
    section_id: str
    section_title: str
    position: int
    answer_value: Any
    answer_text: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def build_answer_records(
    qn: Questionnaire,
    answers: Mapping[str, Any],
    external: Mapping[str, Any] | None = None,
    display_context: Mapping[str, Any] | None = None,
) -> list[AnswerRecord]:
    """Visible, non-empty answers in questionnaire order.

    `display_context` carries values used for formatting (e.g. {"currency": "KES"}).
    """
    eff = effective_answers(qn, answers, external)
    records: list[AnswerRecord] = []
    pos = 0
    for section in qn.sections:
        for q in section.questions:
            pos += 1
            if q.id not in eff:
                continue
            qt = type_for(q)
            value = eff[q.id]
            if qt.is_empty(q, value) and not (q.effective_type == "checkbox" and not q.options):
                continue
            details: dict[str, Any] = {}
            other = eff.get(other_key(q.id))
            if q.allow_other and other:
                selected = value if isinstance(value, list) else [value]
                if q.other_option in selected:
                    details["other"] = str(other).strip()
            if q.effective_type == "currency":
                cur = q.currency
                if q.currency_from and display_context:
                    cur = display_context.get(q.currency_from) or cur
                if cur:
                    details["currency"] = cur
            if q.tags:
                details["tags"] = list(q.tags)
            records.append(
                AnswerRecord(
                    question_id=q.id,
                    question_label=q.label,
                    question_type=q.type,
                    section_id=section.id,
                    section_title=section.title,
                    position=pos,
                    answer_value=qt.serialize(q, value),
                    answer_text=qt.format(q, value, details),
                    details=details,
                )
            )
    return records


def records_by_section(records: list[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    """Group stored answer dicts by section title, preserving order."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in sorted(records, key=lambda r: r.get("position", 0)):
        groups.setdefault(r.get("section_title") or r.get("section_id") or "", []).append(r)
    return list(groups.items())
