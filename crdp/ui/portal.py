"""Client portal wizard: Client Info → Project Type → Questionnaire → Review → Submit → Reports."""
from __future__ import annotations

from html import escape
from typing import Any

import streamlit as st

from ..container import Container
from ..engine import (
    Questionnaire,
    Section,
    build_answer_records,
    external_context,
    overall_progress,
    section_progress,
    validate_section,
    visibility_map,
    visible_sections,
)
from ..services import DraftSubmission, RepositoryError, SubmissionValidationError
from ..services.submission_service import _currency_context
from .common import portal_state, reset_portal, session_id
from .widgets import RenderContext, render_question

STEPS = ["Client Information", "Project Type", "Questionnaire", "Review", "Submit", "Reports"]


def widget_key(qn: Questionnaire, qid: str) -> str:
    return f"w::{qn.key}::v{qn.version}::{qid}"


# ---------------------------------------------------------------------------- helpers
def _steps_bar(current: int) -> None:
    html = "".join(
        f"<span class='crdp-step {'active' if i == current else 'done' if i < current else ''}'>"
        f"{i}. {name}</span>" for i, name in enumerate(STEPS, 1)
    )
    st.markdown(f"<div class='crdp-steps'>{html}</div>", unsafe_allow_html=True)


def _apply_defaults(qn: Questionnaire, answers: dict[str, Any]) -> None:
    for q in qn.questions():
        if q.default is not None and q.id not in answers:
            answers[q.id] = q.default


def render_section(qn: Questionnaire, section: Section, answers: dict[str, Any], external: dict[str, Any],
                   display: dict[str, Any], show_errors: bool, max_mb: float) -> None:
    ctx = RenderContext(answers=answers, display=display, show_errors=show_errors, max_upload_mb=max_mb)
    for q in section.questions:
        # recomputed per question so a follow-up appears as soon as its trigger is answered
        _, vis = visibility_map(qn, answers, external)
        if not vis.get(q.id, False):
            continue
        answers[q.id] = render_question(q, widget_key(qn, q.id), ctx)


def _go(step: int, **updates: Any) -> None:
    state = portal_state()
    state["step"] = step
    state.update(updates)
    st.rerun()


# ---------------------------------------------------------------------------- step 1
def _step_client(c: Container, state: dict[str, Any]) -> None:
    qn = c.client_questionnaire()
    st.subheader(qn.title)
    if qn.description:
        st.caption(qn.description)
    show = "client" in state["errors"]
    with st.container(border=True):
        for section in qn.sections:
            render_section(qn, section, state["client"], {}, {}, show, c.settings.max_upload_mb)
    st.caption("Fields marked * are required.")
    if st.button("Continue →", type="primary", key="nav_client_next"):
        errs = {}
        for s in qn.sections:
            errs.update(validate_section(qn, s, state["client"]))
        if errs:
            state["errors"]["client"] = True
            st.session_state["crdp_flash"] = f"Please complete {len(errs)} highlighted field(s)."
            st.rerun()
        state["errors"].pop("client", None)
        _go(2)


# ---------------------------------------------------------------------------- step 2
def _step_project_type(c: Container, state: dict[str, Any]) -> None:
    st.subheader("What would you like built?")
    st.caption("Choose the closest match — the questions that follow adapt to your choice.")
    cols = st.columns(2)
    for i, pt in enumerate(c.project_types):
        selected = state["project_type"] == pt.key
        with cols[i % 2], st.container(border=True):
            st.markdown(f"##### {pt.icon} {pt.label}")
            st.caption(pt.description + ("" if pt.dedicated else "  \n_General questionnaire for now._"))
            if st.button("✓ Selected" if selected else "Select", key=f"pt_{pt.key}",
                         type="primary" if selected else "secondary", use_container_width=True):
                if not selected:
                    state["project_type"] = pt.key
                    state["section_idx"] = 0
                st.rerun()
    b1, _, b2 = st.columns([1, 3, 1])
    if b1.button("← Back", key="nav_pt_back"):
        _go(1)
    if b2.button("Continue →", type="primary", key="nav_pt_next", disabled=not state["project_type"]):
        _go(3)


# ---------------------------------------------------------------------------- step 3
def _questionnaire_for(c: Container, state: dict[str, Any]) -> Questionnaire:
    pt = c.project_type(state["project_type"])
    return c.questionnaires.get(pt.questionnaire)


def _step_questionnaire(c: Container, state: dict[str, Any]) -> None:
    qn = _questionnaire_for(c, state)
    answers = state["answers"].setdefault(qn.key, {})
    _apply_defaults(qn, answers)
    external = external_context(state["client"])
    display = _currency_context(state["client"])

    sections = visible_sections(qn, answers, external)
    idx = min(state["section_idx"], len(sections) - 1)
    section = sections[idx]

    with st.sidebar:
        st.markdown(f"**{qn.title}**  \n<span class='crdp-help'>Questionnaire {qn.version_label}</span>",
                    unsafe_allow_html=True)
        st.progress(overall_progress(qn, answers, external), text="Overall progress")
        for i, s in enumerate(sections):
            a, t = section_progress(qn, s, answers, external)
            mark = "▶" if i == idx else ("✓" if t and a == t else "○")
            if st.button(f"{mark} {s.title}  ({a}/{t})", key=f"jump_{s.id}", use_container_width=True,
                         type="primary" if i == idx else "tertiary"):
                state["section_idx"] = i
                st.rerun()

    st.subheader(qn.title)
    st.progress((idx + 1) / len(sections), text=f"Section {idx + 1} of {len(sections)} — {section.title}")
    with st.container(border=True):
        st.markdown(f"### {section.title}")
        if section.description:
            st.caption(section.description)
        render_section(qn, section, answers, external, display,
                       section.id in state["errors"], c.settings.max_upload_mb)

    b1, _, b2 = st.columns([1, 3, 1])
    if b1.button("← Back", key="nav_q_back"):
        if idx == 0:
            _go(2)
        state["section_idx"] = idx - 1
        st.rerun()
    last = idx == len(sections) - 1
    if b2.button("Review →" if last else "Next →", type="primary", key="nav_q_next"):
        errs = validate_section(qn, section, answers, external)
        if errs:
            state["errors"][section.id] = True
            st.session_state["crdp_flash"] = f"Please complete {len(errs)} highlighted question(s)."
            st.rerun()
        state["errors"].pop(section.id, None)
        if last:
            _go(4)
        state["section_idx"] = idx + 1
        st.rerun()


# ---------------------------------------------------------------------------- step 4/5
def _step_review(c: Container, state: dict[str, Any]) -> None:
    qn = _questionnaire_for(c, state)
    pt = c.project_type(state["project_type"])
    answers = state["answers"].get(qn.key, {})
    external = external_context(state["client"])
    st.subheader("Review your answers")
    st.caption("Check everything below. Use **Edit** to change a section, then submit.")

    client_qn = c.client_questionnaire()
    with st.expander("Client Information", expanded=False):
        for r in build_answer_records(client_qn, state["client"]):
            st.markdown(f"**{r.question_label}**  \n{r.answer_text}")
        if st.button("Edit client information", key="edit_client"):
            _go(1)
    st.markdown(f"**Project type:** {pt.icon} {pt.label} · questionnaire {qn.display_name}")

    records = build_answer_records(qn, answers, external, _currency_context(state["client"]))
    by_section: dict[str, list] = {}
    for r in records:
        by_section.setdefault(r.section_id, []).append(r)
    for i, s in enumerate(visible_sections(qn, answers, external)):
        with st.container(border=True):
            h1, h2 = st.columns([5, 1])
            h1.markdown(f"#### {s.title}")
            if h2.button("Edit", key=f"edit_{s.id}", use_container_width=True):
                _go(3, section_idx=i)
            recs = by_section.get(s.id, [])
            if not recs:
                st.caption("No answers in this section.")
            for r in recs:
                st.markdown(f"**{r.question_label}**  \n{r.answer_text}")

    b1, _, b2 = st.columns([1, 2, 2])
    if b1.button("← Back", key="nav_review_back"):
        _go(3)
    if b2.button("✅ Submit requirements", type="primary", key="nav_submit", use_container_width=True):
        _submit(c, state, qn)


def _submit(c: Container, state: dict[str, Any], qn: Questionnaire) -> None:
    draft = DraftSubmission(
        draft_id=state["draft_id"], session_id=session_id(),
        project_type=c.project_type(state["project_type"]),
        client_qn=c.client_questionnaire(), client_answers=state["client"],
        questionnaire=qn, answers=state["answers"].get(qn.key, {}),
    )
    try:
        with st.spinner("Submitting and preparing your reports…"):
            result = c.submissions.submit(draft)
    except SubmissionValidationError as exc:
        if "client" in exc.errors:
            state["errors"]["client"] = True
            st.session_state["crdp_flash"] = "Some client information needs attention."
            _go(1)
        q_errs = exc.errors.get("questionnaire", {})
        sections = visible_sections(qn, draft.answers, external_context(draft.client_answers))
        first = next((i for i, s in enumerate(sections) if s.id in q_errs), 0)
        for sid in q_errs:
            state["errors"][sid] = True
        st.session_state["crdp_flash"] = "Some answers need attention before submitting."
        _go(3, section_idx=first)
    except RepositoryError:
        st.error("We couldn't save your submission just now. Your answers are still here — please try "
                 "again in a moment.", icon="🚫")
        return
    state["result"] = {
        "reference": result.submission.get("reference_code"),
        "business": result.submission.get("business_name"),
        "reports": {t: (r.file_name, r.data) for t, r in result.reports.items()},
        "warnings": result.warnings,
    }
    _go(6)


# ---------------------------------------------------------------------------- step 6
def _step_done(c: Container, state: dict[str, Any]) -> None:
    res = state["result"] or {}
    st.success("Thank you — your requirements have been submitted.", icon="🎉")
    st.markdown(f"Your reference number: <span class='crdp-ref'>{escape(str(res.get('reference', '')))}</span>",
                unsafe_allow_html=True)
    st.caption("Keep this reference for any follow-up. Our team will review your answers and contact you "
               "if anything needs clarification.")
    for w in res.get("warnings", []):
        st.warning(w)
    reports = res.get("reports", {})
    if reports:
        st.markdown("#### Download your copy")
        labels = {"pdf": ("📄 PDF report", "application/pdf"),
                  "xlsx": ("📊 Excel workbook", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                  "csv": ("🧾 CSV data", "text/csv")}
        cols = st.columns(len(reports))
        for col, t in zip(cols, [t for t in ("pdf", "xlsx", "csv") if t in reports]):
            name, data = reports[t]
            col.download_button(labels[t][0], data=data, file_name=name, mime=labels[t][1],
                                use_container_width=True, key=f"dl_{t}")
    st.divider()
    if st.button("Start a new submission", key="restart"):
        reset_portal()
        st.rerun()


# ---------------------------------------------------------------------------- entry
def render(c: Container) -> None:
    state = portal_state()
    st.title("Client Requirements Discovery")
    st.caption(f"{c.settings.org_name} · Tell us what you need — it takes about 10–15 minutes.")
    step = state["step"]
    _steps_bar(step)
    flash = st.session_state.pop("crdp_flash", None)
    if flash:
        st.error(flash, icon="⚠️")

    if step > 1 and not state["client"]:
        step = state["step"] = 1
    if step >= 3 and not state["project_type"]:
        step = state["step"] = 2

    {1: _step_client, 2: _step_project_type, 3: _step_questionnaire,
     4: _step_review, 6: _step_done}.get(step, _step_client)(c, state)
