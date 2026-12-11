"""Admin dashboard: metrics, submissions, detail & workflow, exports, system status."""
from __future__ import annotations

import datetime as dt
import json
from html import escape
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from .. import exports
from ..container import Container
from ..engine import QuestionnaireError, load_questionnaire
from ..engine.answers import records_by_section
from ..engine.versioning import check_lock, load_lock
from ..exports.flatten import format_ts
from ..services import RepositoryError, StatusConflict, SubmissionFilters, WorkflowError
from ..services.auth import AdminSessionState, verify_password
from .common import badge, client_identity

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ---------------------------------------------------------------------------- auth
def _session() -> AdminSessionState:
    if "crdp_admin" not in st.session_state:
        st.session_state["crdp_admin"] = AdminSessionState()
    return st.session_state["crdp_admin"]


def require_admin(c: Container) -> AdminSessionState | None:
    sess = _session()
    s = c.settings
    if sess.authenticated and sess.is_expired(s.admin_session_timeout_minutes):
        sess.logout()
        st.info("Your admin session expired. Please sign in again.")
    if sess.authenticated:
        sess.touch()
        return sess

    st.title("Admin sign-in")
    if not s.admin_configured:
        st.error("Admin access is not configured. Set `ADMIN_PASSWORD_SHA256` (or `ADMIN_PASSWORD`) in "
                 "Streamlit Secrets.", icon="🔒")
        return None
    locked = c.login_throttle.is_locked()
    if locked:
        st.error(f"Too many failed attempts. Try again in {int(locked // 60) + 1} minute(s).", icon="🔒")
        return None
    with st.form("admin_login"):
        name = st.text_input("Your name", max_chars=60, help="Recorded on status changes and in the audit log.")
        pwd = st.text_input("Password", type="password")
        ok = st.form_submit_button("Sign in", type="primary")
    if ok:
        actor = name.strip()[:60] or "admin"
        if verify_password(pwd, s):
            sess.login(actor)
            c.login_throttle.reset()
            c.repo.log_audit("admin.login", "admin", None, actor, {})
            st.rerun()
        c.login_throttle.record_failure()
        c.repo.log_audit("admin.login_failed", "admin", None, actor, {})
        if c.login_throttle.is_locked():
            st.error(f"Too many failed attempts. Sign-in is locked for {s.admin_lockout_minutes} minutes.",
                     icon="🔒")
        else:
            st.error("Incorrect password.")
    return None


# ---------------------------------------------------------------------------- data helpers
def _filters_ui(c: Container) -> SubmissionFilters:
    pt_labels = {p.key: p.label for p in c.project_types}
    with st.container(border=True):
        c1, c2 = st.columns(2)
        pts = c1.multiselect("Project type", list(pt_labels), format_func=lambda k: pt_labels.get(k, k),
                             key="f_pt")
        sts = c2.multiselect("Status", c.workflow.names, key="f_status")
        c3, c4, c5 = st.columns([2, 1, 1])
        search = c3.text_input("Search business, contact, email or reference", key="f_search", max_chars=100)
        d_from = c4.date_input("From", value=None, key="f_from", format="YYYY-MM-DD")
        d_to = c5.date_input("To", value=None, key="f_to", format="YYYY-MM-DD")
    return SubmissionFilters(project_types=pts or None, statuses=sts or None, search=search,
                             date_from=d_from, date_to=d_to)


def _subs_df(subs: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame([{
        "Reference": s.get("reference_code"),
        "Business": s.get("business_name"),
        "Contact": s.get("contact_person"),
        "Project Type": s.get("project_type_label") or s.get("project_type"),
        "Version": f"{s.get('questionnaire_key')} V{s.get('questionnaire_version')}",
        "Status": s.get("status"),
        "Submitted": format_ts(s.get("submitted_at")),
    } for s in subs])


def _parse_ts(v: Any) -> dt.datetime | None:
    try:
        d = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------- tabs
def _tab_dashboard(c: Container) -> None:
    subs = c.repo.list_submissions(SubmissionFilters(limit=5000))
    now = dt.datetime.now(dt.timezone.utc)
    week = [s for s in subs if (_parse_ts(s.get("submitted_at")) or now) >= now - dt.timedelta(days=7)]
    awaiting = [s for s in subs if s.get("status") in c.workflow.awaiting_action]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total submissions", len(subs))
    m2.metric("Last 7 days", len(week))
    m3.metric("Awaiting action", len(awaiting))
    m4.metric("Closed", sum(1 for s in subs if s.get("status") == "Closed"))
    if not subs:
        st.info("No submissions yet. Share the portal link with a prospective client to get started.")
        return

    df = pd.DataFrame(subs)
    g1, g2 = st.columns(2)
    by_status = df["status"].value_counts().reindex(c.workflow.names, fill_value=0).reset_index()
    by_status.columns = ["Status", "Count"]
    fig = px.bar(by_status, x="Count", y="Status", orientation="h", color="Status",
                 color_discrete_map={n: c.workflow.color(n) for n in c.workflow.names}, title="By status")
    fig.update_layout(showlegend=False, height=320, margin=dict(l=0, r=10, t=40, b=0),
                      yaxis=dict(categoryorder="array", categoryarray=list(reversed(c.workflow.names))))
    g1.plotly_chart(fig, use_container_width=True)

    df["Project Type"] = df["project_type_label"].fillna(df["project_type"])
    by_pt = df["Project Type"].value_counts().reset_index()
    by_pt.columns = ["Project Type", "Count"]
    fig2 = px.bar(by_pt, x="Count", y="Project Type", orientation="h", title="By project type",
                  color_discrete_sequence=["#1F3A5F"])
    fig2.update_layout(height=320, margin=dict(l=0, r=10, t=40, b=0), yaxis=dict(categoryorder="total ascending"))
    g2.plotly_chart(fig2, use_container_width=True)

    df["week"] = pd.to_datetime(df["submitted_at"], utc=True, format="ISO8601").dt.to_period("W").dt.start_time
    weekly = df.groupby("week").size().reset_index(name="Submissions")
    if len(weekly) > 1:
        fig3 = px.line(weekly, x="week", y="Submissions", markers=True, title="Submissions per week",
                       color_discrete_sequence=["#1F3A5F"])
        fig3.update_layout(height=260, margin=dict(l=0, r=10, t=40, b=0), xaxis_title=None)
        st.plotly_chart(fig3, use_container_width=True)

    st.markdown("#### Recent submissions")
    st.dataframe(_subs_df(subs[:10]), hide_index=True, use_container_width=True)


def _tab_submissions(c: Container, actor: str) -> None:
    f = _filters_ui(c)
    subs = c.repo.list_submissions(f)
    st.caption(f"{len(subs)} submission(s)")
    if not subs:
        st.info("No submissions match these filters.")
        return
    event = st.dataframe(_subs_df(subs), hide_index=True, use_container_width=True,
                         on_select="rerun", selection_mode="single-row", key="subs_table")
    rows = event.selection.rows if event and hasattr(event, "selection") else []
    if not rows:
        st.caption("Select a row to view the submission.")
        return
    _detail(c, subs[rows[0]]["id"], actor)


def _detail(c: Container, submission_id: str, actor: str) -> None:
    sub = c.repo.get_submission(submission_id)
    if not sub:
        st.error("Submission not found.")
        return
    answers = c.repo.get_answers_for(sub["id"])
    st.divider()
    h1, h2 = st.columns([3, 1])
    # client-supplied text is escaped before it reaches raw HTML (audit finding SEC-01)
    h1.markdown(f"<h3>{escape(str(sub.get('business_name') or ''))}</h3><span class='crdp-help'>"
                f"{escape(str(sub.get('reference_code') or ''))} · {escape(str(sub.get('project_type_label') or ''))}"
                f" · {escape(str(sub.get('questionnaire_key') or ''))} V{escape(str(sub.get('questionnaire_version')))}"
                f" · submitted {format_ts(sub.get('submitted_at'))}</span>", unsafe_allow_html=True)
    h2.markdown(badge(sub["status"], c.workflow.color(sub["status"])), unsafe_allow_html=True)

    t_ans, t_client, t_files, t_status, t_reports, t_audit = st.tabs(
        ["Answers", "Client", "Files", "Status & history", "Reports", "Audit"])

    with t_ans:
        if not answers:
            st.caption("No answers stored.")
        for section, recs in records_by_section(answers):
            with st.expander(section, expanded=True):
                st.dataframe(pd.DataFrame([{"Question": r["question_label"], "Answer": r.get("answer_text")}
                                           for r in recs]), hide_index=True, use_container_width=True)

    with t_client:
        st.dataframe(pd.DataFrame([{"Field": r["question_label"], "Value": r.get("answer_text")}
                                   for r in (sub.get("client_info") or [])]),
                     hide_index=True, use_container_width=True)

    with t_files:
        files = c.repo.list_uploaded_files(sub["id"])
        if not files:
            st.caption("No files uploaded.")
        for f in files:
            c1, c2 = st.columns([4, 1])
            c1.markdown(f"📎 <b>{escape(str(f['original_name']))}</b><br><span class='crdp-help'>"
                        f"{escape(str(f.get('question_id') or ''))} · "
                        f"{(f.get('size_bytes') or 0) / 1024:,.0f} KB</span>", unsafe_allow_html=True)
            url = c.repo.signed_url(f["storage_path"], c.settings.signed_url_ttl_seconds)
            if url:
                c2.link_button("Open", url, use_container_width=True)
            else:
                try:
                    c2.download_button("Download", c.repo.download(f["storage_path"]), file_name=f["original_name"],
                                       key=f"file_{f['id']}", use_container_width=True)
                except Exception:
                    c2.caption("Unavailable")

    with t_status:
        allowed = c.workflow.allowed(sub["status"])
        with st.form(f"status_{sub['id']}"):
            new = st.selectbox("Move to", allowed, index=None, placeholder="Choose next status")
            note = st.text_area("Note (optional)", max_chars=2000, height=80)
            go = st.form_submit_button("Update status", type="primary")
        if go:
            if not new:
                st.warning("Choose a status.")
            else:
                try:
                    c.workflow_service.change_status(sub, new, note, actor)
                    st.toast(f"Status updated to {new}")
                    st.rerun()
                except StatusConflict:
                    st.error("Someone else changed this submission's status. Reload to see the latest.")
                except (WorkflowError, RepositoryError) as exc:
                    st.error(str(exc))
        hist = c.repo.status_history(sub["id"])
        st.dataframe(pd.DataFrame([{"When": format_ts(h.get("changed_at")), "From": h.get("from_status") or "—",
                                    "To": h.get("to_status"), "By": h.get("changed_by"), "Note": h.get("note")}
                                   for h in hist]), hide_index=True, use_container_width=True)

    with t_reports:
        st.caption("Reports are generated from the stored answers, so they always match what the client saw.")
        base = f"{sub.get('reference_code')}"
        biz = (sub.get("business_name") or "client").replace(" ", "_")[:40]
        r1, r2, r3 = st.columns(3)

        def _logged(kind: str):
            return lambda: c.repo.log_audit("report.downloaded", "submission", sub["id"], actor, {"type": kind})

        r1.download_button("📄 Download PDF", exports.submission_pdf(sub, answers, c.settings.org_name,
                                                                    c.settings.org_contact),
                           file_name=f"{base}_{biz}.pdf", mime="application/pdf", use_container_width=True,
                           on_click=_logged("pdf"), key=f"pdf_{sub['id']}")
        r2.download_button("📊 Download Excel", exports.submission_excel(sub, answers),
                           file_name=f"{base}_{biz}.xlsx", mime=XLSX, use_container_width=True,
                           on_click=_logged("xlsx"), key=f"xlsx_{sub['id']}")
        r3.download_button("🧾 Download CSV", exports.submission_csv(sub, answers),
                           file_name=f"{base}_{biz}.csv", mime="text/csv", use_container_width=True,
                           on_click=_logged("csv"), key=f"csv_{sub['id']}")
        if st.button("Regenerate & archive all reports", key=f"regen_{sub['id']}"):
            c.submissions.generate_reports(sub, actor=actor, store=True)
            st.toast("Reports regenerated and archived")
            st.rerun()
        reps = c.repo.list_generated_reports(sub["id"])
        if reps:
            st.markdown("**Archived reports**")
            st.dataframe(pd.DataFrame([{"Generated": format_ts(r.get("generated_at")), "Type": r["report_type"],
                                        "File": r["file_name"], "By": r.get("generated_by"),
                                        "Size (KB)": round((r.get("size_bytes") or 0) / 1024, 1)} for r in reps]),
                         hide_index=True, use_container_width=True)

    with t_audit:
        logs = c.repo.list_audit(entity_id=sub["id"])
        st.dataframe(pd.DataFrame([{"When": format_ts(a.get("created_at")), "Event": a["event_type"],
                                    "By": a.get("actor"), "Details": json.dumps(a.get("payload") or {})}
                                   for a in logs]), hide_index=True, use_container_width=True)


def _tab_export(c: Container, actor: str) -> None:
    st.markdown("Export every response for the submissions matching these filters.")
    f = _filters_ui_export(c)
    subs = c.repo.list_submissions(f)
    st.caption(f"{len(subs)} submission(s) selected")
    if not subs:
        return
    if st.button("Prepare export", type="primary"):
        answers = c.repo.get_answers([s["id"] for s in subs])
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M")
        st.session_state["crdp_export"] = {
            "csv": exports.all_csv(subs, answers), "xlsx": exports.all_excel(subs, answers), "stamp": stamp,
            "count": len(subs),
        }
        c.repo.log_audit("export.all", "submission", None, actor, {"count": len(subs)})
    exp = st.session_state.get("crdp_export")
    if exp:
        st.success(f"Export ready — {exp['count']} submission(s).")
        e1, e2 = st.columns(2)
        e1.download_button("📊 All responses (Excel)", exp["xlsx"], file_name=f"crdp_responses_{exp['stamp']}.xlsx",
                           mime=XLSX, use_container_width=True)
        e2.download_button("🧾 All responses (CSV)", exp["csv"], file_name=f"crdp_responses_{exp['stamp']}.csv",
                           mime="text/csv", use_container_width=True)
        st.caption("Excel includes a Submissions sheet, a long-format Responses sheet, and one wide sheet per "
                   "questionnaire (one row per submission, one column per question).")


def _filters_ui_export(c: Container) -> SubmissionFilters:
    pt_labels = {p.key: p.label for p in c.project_types}
    c1, c2 = st.columns(2)
    pts = c1.multiselect("Project type", list(pt_labels), format_func=lambda k: pt_labels.get(k, k), key="e_pt")
    sts = c2.multiselect("Status", c.workflow.names, key="e_status")
    return SubmissionFilters(project_types=pts or None, statuses=sts or None, limit=10000)


def _tab_system(c: Container) -> None:
    ok, msg = c.repo.health()
    st.markdown(f"**Data backend:** `{c.repo.backend_name}` — {'✅' if ok else '❌'} {msg}")
    if c.repo.backend_name == "sqlite":
        st.warning("Local SQLite backend: fine for development, but data on Streamlit Cloud is not persistent. "
                   "Configure Supabase for production.")
    _, source = client_identity()
    s_ = c.settings
    mode_text = {"browser": "saved in the client's own browser (localStorage); nothing stored server-side "
                            "before submit", "server": "saved in the database behind a private resume link",
                 "off": "disabled"}.get(c.settings.draft_storage, c.settings.draft_storage)
    st.markdown(f"**Drafts:** `{c.settings.draft_storage}`: {mode_text}")
    st.markdown(f"**Spam protection:** honeypot on · throttling key for *this* request: `{source}` · limits "
                f"{s_.throttle_per_client_per_hour}/client/hour, {s_.throttle_per_email_per_day}/email/day, "
                f"{s_.throttle_global_per_hour}/hour overall")
    if source.startswith("browser session"):
        st.caption("No public client IP is visible to the app, so per-client limits fall back to the browser "
                   "session (easier to bypass). The per-email and overall limits still apply.")
    st.markdown("**Questionnaires**")
    rows = []
    lock = load_lock(c.questionnaires.directory)
    problems = {p["file"]: p["problem"] for p in check_lock(c.questionnaires.directory, lock)}
    used_files = {p.questionnaire for p in c.project_types} | {c.catalog.get("client_information")}
    for path in c.questionnaires.all_files():
        try:
            qn = load_questionnaire(path)
            rows.append({"File": path.name, "Key": qn.key, "Version": qn.version, "Sections": len(qn.sections),
                         "Questions": len(qn.questions()), "In catalog": path.name in used_files,
                         "Checksum": qn.checksum[:12], "Status": problems.get(path.name, "OK")})
        except QuestionnaireError as exc:
            rows.append({"File": path.name, "Status": f"INVALID: {exc}"})
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption("Versions are immutable: if a file's content changes, bump its `version` and run "
               "`python scripts/lock_questionnaires.py`.")


# ---------------------------------------------------------------------------- entry
def render(c: Container) -> None:
    sess = require_admin(c)
    if not sess:
        return
    with st.sidebar:
        st.markdown(f"Signed in as **{sess.actor}**")
        st.caption(f"Session times out after {c.settings.admin_session_timeout_minutes} min of inactivity.")
        if st.button("Sign out"):
            c.repo.log_audit("admin.logout", "admin", None, sess.actor, {})
            sess.logout()
            st.rerun()
    st.title("Admin Dashboard")
    t1, t2, t3, t4 = st.tabs(["📈 Overview", "📋 Submissions", "⬇️ Export", "⚙️ System"])
    with t1:
        _tab_dashboard(c)
    with t2:
        _tab_submissions(c, sess.actor)
    with t3:
        _tab_export(c, sess.actor)
    with t4:
        _tab_system(c)
