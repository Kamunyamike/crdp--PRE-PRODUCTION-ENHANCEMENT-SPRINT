"""Streamlit renderers — one per question type, chosen from a registry.

Renderers never know question ids. Canonical answers live in the engine's answers dict and are
passed to the widget on every run (Streamlit drops widget state when a widget isn't rendered,
e.g. on another section page, so widget state alone can't be the source of truth).
"""
from __future__ import annotations

import datetime as dt
from html import escape
from dataclasses import dataclass, field
from typing import Any, Callable

import streamlit as st

from ..engine.models import Question
from ..engine.validation import other_key, validate_question


@dataclass
class RenderContext:
    answers: dict[str, Any]
    display: dict[str, Any] = field(default_factory=dict)  # e.g. client.primary_currency
    show_errors: bool = False  # live inline validation after a failed "Next"
    max_upload_mb: float = 10.0


Renderer = Callable[[Question, str, Any, RenderContext], Any]
_RENDERERS: dict[str, Renderer] = {}


def renderer(*names: str):
    def deco(fn: Renderer) -> Renderer:
        for n in names:
            _RENDERERS[n] = fn
        return fn
    return deco


def _seed(key: str, **kwargs) -> dict[str, Any]:
    """Initial widget value, always taken from the canonical answers dict.

    We never write widget keys through the Session State API, so passing the value each run is
    safe and keeps every widget consistent with the stored answer after page navigation."""
    return kwargs


def label_for(q: Question) -> str:
    return f"{q.label} *" if q.required else q.label


def _group_label(q: Question) -> None:
    """Label for composite widgets (checkbox groups, matrix, uploads), styled like a widget label."""
    req = " <span class='crdp-req'>*</span>" if q.required else ""
    help_html = f"<div class='crdp-help'>{escape(q.help)}</div>" if q.help else ""
    st.markdown(f"<div class='crdp-label'>{escape(q.label)}{req}</div>{help_html}", unsafe_allow_html=True)


# ---------------------------------------------------------------------------- text
@renderer("text")
def _text(q, key, stored, ctx):
    return st.text_input(label_for(q), key=key, help=q.help or None, placeholder=q.placeholder or None,
                         max_chars=int(q.validation.get("max_length", 500)),
                         **_seed(key, value=stored or ""))


@renderer("textarea")
def _textarea(q, key, stored, ctx):
    return st.text_area(label_for(q), key=key, help=q.help or None, placeholder=q.placeholder or None,
                        max_chars=int(q.validation.get("max_length", 5000)), height=120,
                        **_seed(key, value=stored or ""))


# ---------------------------------------------------------------------------- numbers
def _number_widget(q, key, stored, label):
    integer = bool(q.validation.get("integer"))
    if stored is not None:
        stored = int(stored) if integer else float(stored)
    return st.number_input(label, key=key, help=q.help or None, step=1 if integer else 1.0,
                           format="%d" if integer else "%.2f", placeholder="Enter a number",
                           **_seed(key, value=stored))


@renderer("number")
def _number(q, key, stored, ctx):
    label = label_for(q) + (f" ({q.unit})" if q.unit else "")
    return _number_widget(q, key, stored, label)


@renderer("currency")
def _currency(q, key, stored, ctx):
    cur = q.currency
    if q.currency_from:
        cur = ctx.display.get(q.currency_from) or cur
    label = label_for(q) + (f" ({cur})" if cur else "")
    return _number_widget(q, key, stored, label)


# ---------------------------------------------------------------------------- choices
def _other_input(q: Question, key: str, selected: Any, ctx: RenderContext) -> None:
    if not q.allow_other:
        return
    chosen = selected if isinstance(selected, list) else [selected]
    okey = other_key(q.id)
    if q.other_option in chosen:
        wkey = f"{key}__other"
        ctx.answers[okey] = st.text_input(f"Please specify '{q.other_option}' *", key=wkey,
                                          **_seed(wkey, value=ctx.answers.get(okey) or ""))


@renderer("radio")
def _radio(q, key, stored, ctx):
    idx = q.options.index(stored) if stored in q.options else None
    horizontal = len(q.options) <= 4 and sum(len(o) for o in q.options) <= 60
    val = st.radio(label_for(q), q.options, key=key, help=q.help or None, horizontal=horizontal,
                   **_seed(key, index=idx))
    _other_input(q, key, val, ctx)
    return val


@renderer("selectbox")
def _selectbox(q, key, stored, ctx):
    idx = q.options.index(stored) if stored in q.options else None
    val = st.selectbox(label_for(q), q.options, key=key, help=q.help or None,
                       placeholder="Choose an option", **_seed(key, index=idx))
    _other_input(q, key, val, ctx)
    return val


@renderer("multiselect")
def _multiselect(q, key, stored, ctx):
    default = [x for x in (stored or []) if x in q.options]
    val = st.multiselect(label_for(q), q.options, key=key, help=q.help or None,
                         placeholder="Choose one or more", **_seed(key, default=default))
    _other_input(q, key, val, ctx)
    return val


@renderer("checkbox")
def _checkbox(q, key, stored, ctx):
    if not q.options:  # single boolean
        return st.checkbox(label_for(q), key=key, help=q.help or None, **_seed(key, value=bool(stored)))
    _group_label(q)
    chosen = set(stored or [])
    n_cols = 3 if len(q.options) > 6 else 2 if len(q.options) > 3 else 1
    cols = st.columns(n_cols)
    selected: list[str] = []
    for i, opt in enumerate(q.options):
        ck = f"{key}::{i}"
        with cols[i % n_cols]:
            if st.checkbox(opt, key=ck, **_seed(ck, value=opt in chosen)):
                selected.append(opt)
    _other_input(q, key, selected, ctx)
    return selected


@renderer("ranking")
def _ranking(q, key, stored, ctx):
    default = [x for x in (stored or []) if x in q.options]
    val = st.multiselect(label_for(q), q.options, key=key,
                         help=(q.help or "") + " The order you pick items in is their rank.",
                         placeholder="Pick in order of importance", **_seed(key, default=default))
    if val:
        st.caption("Your ranking: " + "  ›  ".join(f"**{i}.** {x}" for i, x in enumerate(val, 1)))
    return val


@renderer("matrix")
def _matrix(q, key, stored, ctx):
    rows = list(q.rows)
    if q.rows_from:
        src = ctx.answers.get(q.rows_from) or []
        rows = [r for r in (src if isinstance(src, list) else [src]) if r]
    _group_label(q)
    stored = stored or {}
    value: dict[str, Any] = {}
    for r in rows:
        rk = f"{key}::{r}"
        c1, c2 = st.columns([2, 5])
        c1.markdown(f"<div class='crdp-matrix-row'>{escape(r)}</div>", unsafe_allow_html=True)
        cur = stored.get(r)
        idx = q.columns.index(cur) if cur in q.columns else None
        with c2:
            value[r] = st.radio(r, q.columns, key=rk, horizontal=True, label_visibility="collapsed",
                                **_seed(rk, index=idx))
    return value


# ---------------------------------------------------------------------------- date/time
@renderer("date")
def _date(q, key, stored, ctx):
    if isinstance(stored, str):
        try:
            stored = dt.date.fromisoformat(stored)
        except ValueError:
            stored = None
    kwargs: dict[str, Any] = {}
    if q.validation.get("future_only"):
        kwargs["min_value"] = dt.date.today()
    return st.date_input(label_for(q), key=key, help=q.help or None, format="YYYY-MM-DD",
                         **kwargs, **_seed(key, value=stored))


@renderer("time")
def _time(q, key, stored, ctx):
    if isinstance(stored, str):
        try:
            stored = dt.time.fromisoformat(stored)
        except ValueError:
            stored = None
    return st.time_input(label_for(q), key=key, help=q.help or None, step=900, **_seed(key, value=stored))


# ---------------------------------------------------------------------------- files
@renderer("file_upload")
def _file_upload(q, key, stored, ctx):
    files: list[dict[str, Any]] = list(stored or [])
    allowed = [e.lower().lstrip(".") for e in q.validation.get("allowed_extensions", [])] or None
    max_mb = min(float(q.validation.get("max_size_mb", ctx.max_upload_mb)), ctx.max_upload_mb)
    max_files = int(q.validation.get("max_files", 10))

    _group_label(q)
    for i, f in enumerate(files):
        c1, c2 = st.columns([6, 1])
        c1.markdown(f"📎 {escape(f['name'])} <span class='crdp-help'>({f['size'] / 1024:,.0f} KB)</span>",
                    unsafe_allow_html=True)
        if c2.button("Remove", key=f"{key}::rm::{i}"):
            files.pop(i)
            ctx.answers[q.id] = files
            st.rerun()

    if len(files) < max_files:
        counter_key = f"{key}::n"
        n = st.session_state.get(counter_key, 0)
        uploads = st.file_uploader("Add files", type=allowed, accept_multiple_files=True,
                                   key=f"{key}::up::{n}", label_visibility="collapsed")
        if uploads:
            known = {(f["name"], f["size"]) for f in files}
            rejected = []
            for up in uploads:
                if up.size > max_mb * 1024 * 1024:
                    rejected.append(f"{up.name} is larger than {max_mb:g} MB")
                    continue
                if (up.name, up.size) in known or len(files) >= max_files:
                    continue
                files.append({"name": up.name, "size": up.size, "type": up.type, "data": up.getvalue()})
            ctx.answers[q.id] = files
            st.session_state[counter_key] = n + 1  # fresh uploader next run
            if rejected:
                st.session_state[f"{key}::rejected"] = rejected
            st.rerun()
        for msg in st.session_state.pop(f"{key}::rejected", []):
            st.warning(msg)
    return files


# ---------------------------------------------------------------------------- dispatch
def render_question(q: Question, key: str, ctx: RenderContext) -> Any:
    fn = _RENDERERS.get(q.effective_type)
    if fn is None:
        st.warning(f"No renderer for question type '{q.effective_type}'.")
        return ctx.answers.get(q.id)
    value = fn(q, key, ctx.answers.get(q.id), ctx)
    if ctx.show_errors:
        for err in validate_question(q, value, ctx.answers.get(other_key(q.id))):
            st.error(err, icon="⚠️")
    return value


def register_renderer(name: str, fn: Renderer) -> None:
    _RENDERERS[name] = fn
