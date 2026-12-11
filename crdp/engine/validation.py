"""Visibility-aware validation and progress.

Visibility is evaluated in questionnaire order over *effective* answers: once a question is
hidden its answer is treated as missing, so a question that depends on a hidden question (in any
earlier section) is hidden too.
"""
from __future__ import annotations

from typing import Any, Mapping

from .conditions import evaluate
from .models import Question, Questionnaire, Section
from .registry import type_for


def other_key(qid: str) -> str:
    return f"{qid}__other"


def external_context(client_answers: Mapping[str, Any] | None) -> dict[str, Any]:
    """Client-information answers exposed to conditions as `client.<id>`."""
    return {f"client.{k}": v for k, v in (client_answers or {}).items()}


def visibility_map(
    qn: Questionnaire, answers: Mapping[str, Any], external: Mapping[str, Any] | None = None
) -> tuple[dict[str, bool], dict[str, bool]]:
    """Return ({section_id: visible}, {question_id: visible})."""
    ctx: dict[str, Any] = dict(external or {})
    ctx.update(answers)
    s_vis: dict[str, bool] = {}
    q_vis: dict[str, bool] = {}
    for s in qn.sections:
        s_ok = evaluate(s.depends_on, ctx)
        s_vis[s.id] = s_ok
        for q in s.questions:
            ok = s_ok and evaluate(q.depends_on, ctx)
            q_vis[q.id] = ok
            if not ok:
                ctx.pop(q.id, None)
    return s_vis, q_vis


def effective_answers(
    qn: Questionnaire, answers: Mapping[str, Any], external: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Answers of visible questions only (plus their 'other' text)."""
    _, q_vis = visibility_map(qn, answers, external)
    out: dict[str, Any] = {}
    for qid, vis in q_vis.items():
        if vis and qid in answers:
            out[qid] = answers[qid]
            ok = other_key(qid)
            if ok in answers:
                out[ok] = answers[ok]
    return out


def visible_sections(qn, answers, external=None) -> list[Section]:
    s_vis, _ = visibility_map(qn, answers, external)
    return [s for s in qn.sections if s_vis[s.id]]


def visible_questions(qn, section, answers, external=None) -> list[Question]:
    _, q_vis = visibility_map(qn, answers, external)
    return [q for q in section.questions if q_vis[q.id]]


def validate_question(q: Question, value: Any, other_text: str | None = None) -> list[str]:
    qt = type_for(q)
    if qt.is_empty(q, value):
        return ["This question is required."] if q.required else []
    errors = qt.validate(q, value)
    if q.allow_other:
        selected = value if isinstance(value, list) else [value]
        if q.other_option in selected and not (other_text or "").strip():
            errors.append(f"Please specify '{q.other_option}'.")
    return errors


def validate_section(
    qn: Questionnaire, section: Section, answers: Mapping[str, Any], external=None
) -> dict[str, list[str]]:
    errors: dict[str, list[str]] = {}
    for q in visible_questions(qn, section, answers, external):
        errs = validate_question(q, answers.get(q.id), answers.get(other_key(q.id)))
        if errs:
            errors[q.id] = errs
    return errors


def validate_questionnaire(
    qn: Questionnaire, answers: Mapping[str, Any], external=None
) -> dict[str, dict[str, list[str]]]:
    result: dict[str, dict[str, list[str]]] = {}
    for s in visible_sections(qn, answers, external):
        errs = validate_section(qn, s, answers, external)
        if errs:
            result[s.id] = errs
    return result


def section_progress(qn, section, answers, external=None) -> tuple[int, int]:
    """(answered, visible) question counts for progress indicators."""
    qs = visible_questions(qn, section, answers, external)
    answered = sum(1 for q in qs if not type_for(q).is_empty(q, answers.get(q.id)))
    return answered, len(qs)


def overall_progress(qn, answers, external=None) -> float:
    done = total = 0
    for s in visible_sections(qn, answers, external):
        a, t = section_progress(qn, s, answers, external)
        done, total = done + a, total + t
    return done / total if total else 0.0
