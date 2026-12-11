"""Browser-local draft storage (localStorage) via a tiny Streamlit Components v2 component.

The JavaScript runs in the app page, so it uses the app origin's localStorage. Python sends
an operation per run ("save" with a JSON payload, "clear", or "none"); on first mount the
component reads the stored value once and reports it back with setStateValue. That costs one extra
rerun, and only then.

The component never renders HTML (no innerHTML), so nothing read from storage reaches the DOM.
Everything read back is validated in Python (`services.drafts.parse_browser_draft`).

Tests: Streamlit's AppTest can't execute JavaScript. Setting CRDP_FAKE_BROWSER_STORAGE=1 swaps in
an in-process store that behaves like one browser shared by every session in the process.
"""
from __future__ import annotations

import os
from typing import Any

import streamlit as st

STORAGE_KEY = "crdp.draft.v1"
_COMPONENT_KEY = "crdp_draft_store"

_JS = """
export default function(component) {
  const { data, setStateValue } = component;
  const KEY = data.storage_key;
  try {
    if (data.op === 'save' && typeof data.payload === 'string') { localStorage.setItem(KEY, data.payload); }
    if (data.op === 'clear') { localStorage.removeItem(KEY); }
  } catch (e) { /* storage disabled (private mode / policy): drafts simply aren't kept */ }
  if (!data.loaded) {
    let v = '';
    try { v = localStorage.getItem(KEY) || ''; } catch (e) { v = ''; }
    setStateValue('stored', v);
  }
}
"""

_component = None
_FAKE_STORE: dict[str, str] = {}


def _fake() -> bool:
    return os.environ.get("CRDP_FAKE_BROWSER_STORAGE") == "1"


def sync(op: str = "none", payload: str | None = None) -> str | None:
    """Apply `op` in the browser and return the value stored when the page first loaded.

    Returns None until the browser has reported (the first run of a session), then a string
    ("" = no draft). The returned value is the *initial* one; callers track later changes.
    """
    loaded = "crdp_ls_initial" in st.session_state
    if _fake():
        if op == "save" and isinstance(payload, str):
            _FAKE_STORE[STORAGE_KEY] = payload
        elif op == "clear":
            _FAKE_STORE.pop(STORAGE_KEY, None)
        if not loaded:
            st.session_state["crdp_ls_initial"] = _FAKE_STORE.get(STORAGE_KEY, "")
        return st.session_state["crdp_ls_initial"]

    global _component
    if _component is None:
        _component = st.components.v2.component("crdp_browser_draft_store", js=_JS)
    with st.container(key="crdp_ls_holder"):  # hidden by CSS; JS still runs
        result = _component(
            key=_COMPONENT_KEY,
            data={"storage_key": STORAGE_KEY, "op": op, "payload": payload if op == "save" else None,
                  "loaded": loaded},
            on_stored_change=lambda: None,
        )
    stored: Any = getattr(result, "stored", None)
    if not loaded and stored is not None:
        st.session_state["crdp_ls_initial"] = stored if isinstance(stored, str) else ""
    return st.session_state.get("crdp_ls_initial")


def fake_store_clear() -> None:
    """Test helper: forget everything in the simulated browser."""
    _FAKE_STORE.clear()


def fake_store_get() -> str | None:
    return _FAKE_STORE.get(STORAGE_KEY)
