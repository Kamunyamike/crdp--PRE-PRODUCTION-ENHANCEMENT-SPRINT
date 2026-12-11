"""Shared UI plumbing: cached container, session state, styles."""
from __future__ import annotations

import uuid
from typing import Any

import streamlit as st

from ..container import Container, build_container
from ..logging_config import get_logger

log = get_logger("ui")

CSS = """
<style>
  .block-container {max-width: 1000px; padding-top: 2rem;}
  .crdp-help {color: rgba(100,116,139,1); font-size: 0.85rem; margin-bottom: .35rem;}
  .crdp-label {font-size: 0.875rem; margin: .4rem 0 .25rem 0;}
  .crdp-req {color: #dc2626;}
  section[data-testid="stSidebar"] button[data-testid^="stBaseButton"] {justify-content: flex-start !important;}
  section[data-testid="stSidebar"] button[data-testid^="stBaseButton"] > div {justify-content: flex-start !important; width: 100%;}
  section[data-testid="stSidebar"] button[data-testid^="stBaseButton"] p {text-align: left !important;}
  .crdp-matrix-row {padding-top: 0.45rem; font-weight: 500;}
  .crdp-steps {display:flex; gap:.4rem; flex-wrap:wrap; margin: .2rem 0 1.2rem 0;}
  .crdp-step {padding:.25rem .7rem; border-radius:999px; font-size:.8rem;
              border:1px solid rgba(148,163,184,.5); color: rgba(100,116,139,1);}
  .crdp-step.active {background:#1F3A5F; color:#fff; border-color:#1F3A5F;}
  .crdp-step.done {border-color:#16a34a; color:#16a34a;}
  .crdp-badge {display:inline-block; padding:.1rem .55rem; border-radius:999px; color:#fff;
               font-size:.78rem; font-weight:600;}
  .crdp-ref {font-family: ui-monospace, monospace; font-size: 1.4rem; font-weight: 700;}
  div[data-testid="stMetricValue"] {font-size: 1.8rem;}
  /* browser draft-storage component: functional only, nothing to see */
  .st-key-crdp_ls_holder {position: absolute !important; left: -10000px !important; width: 1px !important;
                          height: 1px !important; overflow: hidden !important;}
  /* honeypot: kept in the DOM for bots, off-screen for people */
  .st-key-crdp_hp {position: absolute !important; left: -10000px !important; top: auto !important;
                   width: 1px !important; height: 1px !important; overflow: hidden !important;}
</style>
"""


@st.cache_resource(show_spinner=False)
def get_container() -> Container:
    return build_container()


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def session_id() -> str:
    if "crdp_session_id" not in st.session_state:
        st.session_state["crdp_session_id"] = str(uuid.uuid4())
    return st.session_state["crdp_session_id"]


def client_identity() -> tuple[str, str]:
    """(hashed throttling key, source). Only a *public* address is trusted as a client identity:
    behind a proxy that reports a private/loopback address, every visitor would otherwise share
    one key and the per-client limit would become app-wide. Falls back to the session."""
    import ipaddress

    from ..services.throttle import hash_client_key

    candidates: list[tuple[str, str]] = []
    try:
        fwd = st.context.headers.get("X-Forwarded-For") or ""
        if isinstance(fwd, str) and fwd.strip():
            candidates.append((fwd.split(",")[0].strip(), "X-Forwarded-For"))
        ip = st.context.ip_address
        if isinstance(ip, str) and ip:
            candidates.append((ip, "socket IP"))
    except Exception:
        pass
    for raw, source in candidates:
        try:
            if ipaddress.ip_address(raw).is_global:
                return hash_client_key(raw), source
        except ValueError:
            continue
    return hash_client_key(f"session:{session_id()}"), "browser session (no public client IP visible)"


def portal_state() -> dict[str, Any]:
    if "crdp_portal" not in st.session_state:
        reset_portal()
    return st.session_state["crdp_portal"]


def reset_portal() -> None:
    # drop widget keys of the previous draft so a new one starts clean
    for k in [k for k in st.session_state.keys() if str(k).startswith("w::")]:
        del st.session_state[k]
    st.session_state["crdp_portal"] = {
        "step": 1,
        "draft_id": str(uuid.uuid4()),
        "client": {},
        "project_type": None,
        "answers": {},        # questionnaire key → answers dict
        "section_idx": 0,
        "errors": {},
        "result": None,
        "draft_token": None,   # resume token (also in the page URL as ?resume=...)
        "honeypot": "",
    }


def badge(text: str, color: str) -> str:
    from html import escape
    return f"<span class='crdp-badge' style='background:{escape(color)}'>{escape(text)}</span>"


def fatal(message: str, exc: Exception | None = None) -> None:
    if exc is not None:
        log.exception(message)
    st.error(message, icon="🚫")
    st.stop()
