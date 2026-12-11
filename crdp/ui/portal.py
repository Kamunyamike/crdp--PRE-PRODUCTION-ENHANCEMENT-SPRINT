"""Client portal wizard: Client Info → Project Type → Questionnaire → Review → Submit → Reports."""
from __future__ import annotations

import hashlib
import json
import time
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
from ..logging_config import get_logger
from ..services import (
    DraftState,
    DraftSubmission,
    RepositoryError,
    SpamRejected,
    SubmissionThrottled,
    SubmissionValidationError,
)
from ..services.drafts import (
    TOKEN_PARAM,
    encode_answers,
    new_token,
    parse_browser_draft,
    payload_from_state,
)
from . import browser_storage
from ..services.submission_service import _currency_context
from .common import client_identity, get_container, portal_state, reset_portal, session_id

log = get_logger("portal")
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
    c = get_container()
    if c.settings.draft_storage == "server":
        _autosave(c, state)
    st.rerun()  # browser-mode drafts are written by _local_sync at the end of the next run


# ---------------------------------------------------------------------------- drafts (save & resume)
def _client_key() -> str:
    return client_identity()[0]


def _draft_state(c: Container, state: dict[str, Any]) -> DraftState:
    versions = {}
    for key in state["answers"]:
        qn = c.current_questionnaire_for_key(key)
        if qn is not None:
            versions[key] = qn.version
    return DraftState(step=state["step"], section_idx=state["section_idx"], project_type=state["project_type"],
                      draft_id=state["draft_id"], client=state["client"], answers=state["answers"],
                      versions=versions)


def _autosave(c: Container, state: dict[str, Any]) -> None:
    """Save the draft whenever it changed. Starts only after step 1 (where consent is given)."""
    if state["step"] not in (2, 3, 4) or not state["client"] or state.get("result"):
        return
    _ensure_token_in_url(state)
    ds = _draft_state(c, state)
    fingerprint = hashlib.sha256(json.dumps(
        [ds.step, ds.section_idx, ds.project_type, encode_answers(ds.client),
         {k: encode_answers(v) for k, v in ds.answers.items()}], sort_keys=True, default=str).encode()).hexdigest()
    if fingerprint == state.get("draft_fp"):
        return
    try:
        if not state.get("draft_token"):
            state["draft_token"] = new_token()
            state["url_pending"] = True
            c.drafts.purge_expired()
        current_key = None
        if state["project_type"]:
            current_key = c.questionnaires.get(c.project_type(state["project_type"]).questionnaire).key
        c.drafts.save(state["draft_token"], ds, current_key)
        state["draft_fp"], state["draft_saved_at"] = fingerprint, time.time()
        state.pop("draft_error", None)
        _ensure_token_in_url(state)
    except Exception:
        log.exception("draft save failed")
        state["draft_error"] = True


def _ensure_token_in_url(state: dict[str, Any], completed_run: bool = False) -> None:
    """Put the resume key in the address bar.

    Defensive: a newly created key stays 'pending' and is re-sent by the next run that finishes
    normally (completed_run=True), so the URL is guaranteed to carry it even if an update sent
    just before a rerun were lost. Verified in Chrome: the key is in location.href immediately
    after step 1 and a refresh at that point restores the draft."""
    token = state.get("draft_token")
    if not token:
        return
    if state.get("url_pending") or st.query_params.get(TOKEN_PARAM) != token:
        st.query_params[TOKEN_PARAM] = token
        if completed_run:
            state["url_pending"] = False


def _maybe_resume(c: Container) -> None:
    token = st.query_params.get(TOKEN_PARAM)
    state = portal_state()
    if not token or token in (state.get("draft_token"), state.get("resume_checked")):
        return
    state["resume_checked"] = token
    try:
        ds = c.drafts.load(token, c.current_questionnaire_for_key)
    except Exception:
        log.exception("draft load failed")
        ds = None
    if ds is None:
        del st.query_params[TOKEN_PARAM]
        st.session_state["crdp_info"] = ("That resume link has expired or the questionnaire was already "
                                         "submitted. You can start a new one below.")
        return
    reset_portal()
    state = portal_state()
    known = {p.key for p in c.project_types}
    state.update({
        "url_pending": False,
        "client": ds.client, "answers": ds.answers,
        "project_type": ds.project_type if ds.project_type in known else None,
        "section_idx": ds.section_idx, "draft_token": token, "resume_checked": token,
        "draft_id": ds.draft_id or state["draft_id"],
        "step": ds.step if ds.step in (2, 3, 4) else 2,
    })
    if state["step"] >= 3 and not state["project_type"]:
        state["step"] = 2
    if ds.dropped:
        st.session_state["crdp_info"] = (
            f"Welcome back! We've updated the questionnaire since you started, so {len(ds.dropped)} earlier "
            "answer(s) need to be given again. Everything else has been kept.")
    else:
        st.session_state["crdp_info"] = "Welcome back! Your saved answers have been restored."


def _draft_notice(state: dict[str, Any]) -> None:
    if state["step"] not in (2, 3, 4) or not state.get("draft_token"):
        return
    with st.expander("💾 Your answers are saved automatically: continue later", expanded=False):
        if state.get("draft_error"):
            st.warning("We couldn't save your latest changes just now; we'll keep trying.")
        try:
            base = (st.context.url or "").split("?")[0]
        except Exception:
            base = ""
        link = f"{base}?{TOKEN_PARAM}={state['draft_token']}" if base else f"?{TOKEN_PARAM}={state['draft_token']}"
        st.caption("Keep this private link to continue on this or another device. Anyone with the link can "
                   "see your answers. Drafts are kept for 30 days. Uploaded files are not saved in drafts; "
                   "attach them before you submit.")
        st.code(link, language=None)


# ---------------------------------------------------------------------------- drafts in the browser
def _has_input(answers: dict[str, Any]) -> bool:
    """True once the client has typed or chosen something (empty widgets store "", None, [] or False)."""
    return any(v not in (None, "", [], {}, False) for k, v in answers.items() if not str(k).endswith("__other"))


def _draft_eligible(state: dict[str, Any]) -> bool:
    """Drafts start after step 1 (where consent is given) and stop once submitted."""
    return state["step"] in (2, 3, 4) and bool(state["client"]) and not state.get("result")


def _local_sync(c: Container, state: dict[str, Any]) -> None:
    """End of every run in browser mode: write the draft if it changed, apply a pending clear,
    and notice a draft left from an earlier visit."""
    op = st.session_state.pop("crdp_ls_pending_op", "none")
    payload = None
    if op != "clear" and _draft_eligible(state):
        ds = _draft_state(c, state)
        fingerprint = hashlib.sha256(json.dumps(
            [ds.step, ds.section_idx, ds.project_type, encode_answers(ds.client),
             {k: encode_answers(v) for k, v in ds.answers.items()}], sort_keys=True, default=str).encode()
        ).hexdigest()
        if fingerprint != state.get("local_fp"):
            op = "save"
            payload = json.dumps(payload_from_state(ds, c.settings.draft_retention_days), default=str)
            state["local_fp"] = fingerprint
    if op in ("save", "clear"):
        st.session_state["crdp_ls_decided"] = True  # the stored draft from page load is now superseded
    initial = browser_storage.sync(op, payload)

    if not initial or st.session_state.get("crdp_ls_decided") or "crdp_ls_pending" in st.session_state:
        return
    if state["step"] != 1 or _has_input(state["client"]) or state.get("result"):
        st.session_state["crdp_ls_decided"] = True  # already working on something new
        return
    ds = parse_browser_draft(initial, c.current_questionnaire_for_key, c.client_questionnaire())
    if ds is None:  # expired, tampered or from an incompatible format: remove it quietly
        st.session_state["crdp_ls_decided"] = True
        st.session_state["crdp_ls_pending_op"] = "clear"
        st.rerun()  # apply the clear now rather than on the visitor's next interaction
    st.session_state["crdp_ls_pending"] = ds
    st.rerun()  # show the Resume / Discard prompt at the top of the page


def _resume_local(c: Container) -> None:
    ds = st.session_state.pop("crdp_ls_pending", None)
    st.session_state["crdp_ls_decided"] = True
    if ds is None:
        return
    reset_portal()
    state = portal_state()
    known = {p.key for p in c.project_types}
    state.update({
        "client": ds.client, "answers": ds.answers,
        "project_type": ds.project_type if ds.project_type in known else None,
        "section_idx": ds.section_idx, "draft_id": ds.draft_id or state["draft_id"],
        "step": ds.step if ds.step in (2, 3, 4) else 2, "local_fp": None,
    })
    if state["step"] >= 3 and not state["project_type"]:
        state["step"] = 2
    if ds.dropped:
        st.session_state["crdp_info"] = (
            f"Welcome back! We've updated the questionnaire since you started, so {len(ds.dropped)} earlier "
            "answer(s) need to be given again. Everything else has been kept.")
    else:
        st.session_state["crdp_info"] = "Welcome back! Your draft has been restored."


def _discard_local(restart: bool = False) -> None:
    st.session_state.pop("crdp_ls_pending", None)
    st.session_state["crdp_ls_decided"] = True
    st.session_state["crdp_ls_pending_op"] = "clear"
    if restart:
        reset_portal()
    st.session_state["crdp_info"] = "Draft discarded. You're starting a new submission."


def _local_draft_prompt(c: Container) -> None:
    ds = st.session_state.get("crdp_ls_pending")
    if ds is None or st.session_state.get("crdp_ls_decided"):
        return
    with st.container(border=True):
        st.markdown("#### 💾 You have an unfinished draft")
        business = escape(str(ds.client.get("business_name") or "your business"))
        where = "Client information"
        if ds.project_type:
            try:
                where = c.project_type(ds.project_type).label
            except KeyError:
                pass
        saved = ""
        if ds.saved_at:
            try:
                import datetime as _dt
                saved = _dt.datetime.fromisoformat(ds.saved_at).strftime(" · last saved %d %b %Y, %H:%M UTC")
            except ValueError:
                saved = ""
        st.markdown(f"<span class='crdp-help'>{business} · {escape(where)}{escape(saved)}</span>",
                    unsafe_allow_html=True)
        b1, b2, _ = st.columns([2, 2, 3])
        b1.button("Resume Previous Draft", type="primary", key="ls_resume", on_click=_resume_local, args=(c,),
                  use_container_width=True)
        b2.button("Discard Draft", key="ls_discard", on_click=_discard_local, use_container_width=True)
        st.caption("Drafts are saved only in this browser on this device. Starting a new submission "
                   "replaces the draft. On a shared computer, discard it when you're done.")


def _local_draft_notice(state: dict[str, Any]) -> None:
    if not _draft_eligible(state):
        return
    with st.expander("💾 Your progress is saved in this browser", expanded=False):
        st.caption("If you refresh or close this page, come back on this device and choose "
                   "**Resume Previous Draft**. Uploaded files are not saved in drafts; attach them before "
                   "you submit. On a shared computer, discard the draft when you're done.")
        st.button("Discard Draft and start over", key="ls_discard_inline", on_click=_discard_local,
                  kwargs={"restart": True})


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
    # Honeypot: positioned off-screen by CSS (.st-key-crdp_hp). People never see it; simple bots fill it.
    with st.container(key="crdp_hp"):
        state["honeypot"] = st.text_input("Leave this field empty", key="hp_website", autocomplete="off")
    # on_click callback: validation runs before the page renders, so step 2 appears in the same run.
    st.button("Continue →", type="primary", key="nav_client_next", on_click=_client_continue, args=(c,))


def _client_continue(c: Container) -> None:
    state = portal_state()
    qn = c.client_questionnaire()
    errs: dict[str, list[str]] = {}
    for s in qn.sections:
        errs.update(validate_section(qn, s, state["client"]))
    if errs:
        state["errors"]["client"] = True
        st.session_state["crdp_flash"] = f"Please complete {len(errs)} highlighted field(s)."
        return
    state["errors"].pop("client", None)
    state["step"] = 2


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
        honeypot=state.get("honeypot", ""), client_key=_client_key(),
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
    except SpamRejected:
        st.error("We couldn't accept this submission. If you're seeing this message, please contact us "
                 "directly and we'll help.", icon="🚫")
        return
    except SubmissionThrottled as exc:
        minutes = int(exc.retry_after_seconds // 60) + 1
        st.warning(f"We've received several submissions from you recently. Please try again in about "
                   f"{minutes} minute(s). Your answers are saved, so you won't lose anything.", icon="⏳")
        return
    except RepositoryError:
        st.error("We couldn't save your submission just now. Your answers are still here — please try "
                 "again in a moment.", icon="🚫")
        return
    if state.get("draft_token"):
        try:
            c.drafts.delete(state["draft_token"])
        except Exception:
            log.exception("draft delete failed")
        state["draft_token"] = None
    if TOKEN_PARAM in st.query_params:
        del st.query_params[TOKEN_PARAM]
    if c.settings.draft_storage == "browser":
        st.session_state["crdp_ls_pending_op"] = "clear"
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
        if TOKEN_PARAM in st.query_params:
            del st.query_params[TOKEN_PARAM]
        st.rerun()


# ---------------------------------------------------------------------------- entry
def render(c: Container) -> None:
    mode = c.settings.draft_storage
    if mode == "server":
        _maybe_resume(c)
    state = portal_state()
    st.title("Client Requirements Discovery")
    st.caption(f"{c.settings.org_name} · Tell us what you need — it takes about 10–15 minutes.")
    step = state["step"]
    _steps_bar(step)
    flash = st.session_state.pop("crdp_flash", None)
    if flash:
        st.error(flash, icon="⚠️")
    info = st.session_state.pop("crdp_info", None)
    if info:
        st.info(info, icon="💾")

    if step > 1 and not state["client"]:
        step = state["step"] = 1
    if step >= 3 and not state["project_type"]:
        step = state["step"] = 2

    if mode == "browser":
        _local_draft_prompt(c)
        _local_draft_notice(state)
    elif mode == "server":
        _draft_notice(state)
    {1: _step_client, 2: _step_project_type, 3: _step_questionnaire,
     4: _step_review, 6: _step_done}.get(step, _step_client)(c, state)
    if mode == "browser":
        _local_sync(c, state)
    elif mode == "server":
        _autosave(c, state)  # widget edits (navigation saves via _go)
        if state["step"] in (2, 3, 4):
            _ensure_token_in_url(state, completed_run=True)
