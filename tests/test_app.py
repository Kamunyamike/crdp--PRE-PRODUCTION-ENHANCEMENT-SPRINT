"""End-to-end UI tests with Streamlit's AppTest (no browser needed)."""
import datetime as dt
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "views" / "portal_page.py")
ADMIN = str(Path(__file__).resolve().parent.parent / "views" / "admin_page.py")
PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_BACKEND", "sqlite")
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "app.sqlite3"))
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    monkeypatch.setenv("CRDP_FAKE_BROWSER_STORAGE", "1")   # AppTest can't run JS; simulate one browser
    monkeypatch.delenv("DRAFT_STORAGE", raising=False)      # default mode: browser
    from crdp.ui import browser_storage
    browser_storage.fake_store_clear()
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()
    browser_storage.fake_store_clear()


@pytest.fixture
def server_drafts(monkeypatch):
    monkeypatch.setenv("DRAFT_STORAGE", "server")
    st.cache_resource.clear()


def _fill_client(at):
    vals = {"Business Name": "Susan Beauty", "Contact Person": "Susan W", "Email": "susan@example.com",
            "Phone Number": "+254 712 345678", "Business Location": "Nairobi"}
    for w in at.text_input:
        for k, v in vals.items():
            if w.label.startswith(k):
                w.input(v)
    at.run()
    for w in at.radio:
        w.set_value(w.options[0])
    at.time_input[0].set_value(dt.time(8))
    at.time_input[1].set_value(dt.time(20))
    for c in at.checkbox:
        if c.label.startswith("I agree"):
            c.check()
    at.run()


def _fill_visible(at):
    """Give every visible, unanswered widget a valid value."""
    for w in at.radio:
        if w.value is None:
            opts = [o for o in w.options if o not in ("None", "Custom", "Other")]
            w.set_value(opts[0])
    groups: set[str] = set()
    for c in at.checkbox:
        group = c.key.rsplit("::", 1)[0] if c.key and c.key.count("::") >= 4 else None
        if group and group not in groups and not any(x.value for x in at.checkbox if x.key.startswith(group + "::")):
            groups.add(group)
            if c.label not in ("None", "Other", "Custom", "Everything"):
                c.check()
            else:
                next(x for x in at.checkbox if x.key.startswith(group + "::") and
                     x.label not in ("None", "Other", "Custom", "Everything")).check()
    for m in at.multiselect:
        if not m.value:
            m.set_value(m.options[:2])
    for t in at.text_area:
        if not t.value:
            t.input("This is a detailed enough answer for the test.")
    for n in at.number_input:
        if n.value is None:
            n.set_value(5)
    for d in at.date_input:
        if d.value is None and d.key and d.key.startswith("w::"):
            d.set_value(dt.date.today() + dt.timedelta(days=45))
    at.run()


def test_full_client_journey():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    # validation blocks an empty client form
    at.button(key="nav_client_next").click().run()
    assert any("highlighted" in e.value for e in at.error)

    _fill_client(at)
    at.button(key="nav_client_next").click().run()
    assert at.subheader[0].value == "What would you like built?"
    at.button(key="pt_inventory_pos").click().run()
    at.button(key="nav_pt_next").click().run()

    seen = []
    for _ in range(20):  # sections A–M
        heading = next(m.value for m in at.markdown if m.value.startswith("### "))
        seen.append(heading)
        for _ in range(3):  # conditionals may reveal more questions
            _fill_visible(at)
        nxt = at.button(key="nav_q_next")
        nxt.click().run()
        assert not at.exception, at.exception
        if at.subheader and at.subheader[0].value == "Review your answers":
            break
    assert len(seen) == 13 and seen[0] == "### A. Products & Inventory" and seen[-1] == "### M. Project Priorities"

    at.button(key="nav_submit").click().run()
    assert not at.exception
    assert any("submitted" in s.value for s in at.success)
    assert any("CRDP-" in m.value for m in at.markdown)
    labels = [b.label for b in at.get("download_button")]
    assert any("PDF" in x for x in labels) and any("Excel" in x for x in labels) and any("CSV" in x for x in labels)


def test_conditional_question_appears_live():
    at = AppTest.from_file(APP, default_timeout=60).run()
    _fill_client(at)
    at.button(key="nav_client_next").click().run()
    at.button(key="pt_inventory_pos").click().run()
    at.button(key="nav_pt_next").click().run()
    # jump to Sales & POS
    at.button(key="jump_sales_pos").click().run()
    labels = lambda: [r.label for r in at.radio]  # noqa: E731
    assert not any(x.startswith("Track Customer Balances") for x in labels())
    next(r for r in at.radio if r.label.startswith("Customer Credit Sales")).set_value("Yes").run()
    assert any(x.startswith("Track Customer Balances") for x in labels())
    # currency label follows the client's primary currency (KES chosen as first option)
    assert any("(KES)" in n.label for n in at.number_input)


def test_answers_survive_section_navigation():
    at = AppTest.from_file(APP, default_timeout=60).run()
    _fill_client(at)
    at.button(key="nav_client_next").click().run()
    at.button(key="pt_inventory_pos").click().run()
    at.button(key="nav_pt_next").click().run()
    next(r for r in at.radio if r.label.startswith("Barcode")).set_value("Generate").run()
    at.button(key="jump_tax_compliance").click().run()
    at.button(key="jump_products_inventory").click().run()
    assert next(r for r in at.radio if r.label.startswith("Barcode")).value == "Generate"


def test_admin_requires_login_and_shows_dashboard():
    at = AppTest.from_file(ADMIN, default_timeout=60).run()
    assert at.title[0].value == "Admin sign-in"
    at.text_input[0].input("Grace")
    at.text_input[1].input("wrong")
    at.button[0].click().run()
    assert any("Incorrect" in e.value for e in at.error)
    at.text_input[1].input(PASSWORD)
    at.button[0].click().run()
    assert not at.exception
    assert at.title[0].value == "Admin Dashboard"
    assert any(m.label == "Total submissions" for m in at.metric)


def test_admin_lockout():
    at = AppTest.from_file(ADMIN, default_timeout=60).run()
    for _ in range(5):
        at.text_input[1].input("bad")
        at.button[0].click().run()
    assert any("Too many failed attempts" in e.value for e in at.error)


def test_router_serves_portal_by_default():
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=60).run()
    assert not at.exception
    assert at.title[0].value == "Client Requirements Discovery"


# ---------------------------------------------------------------------------- v1.1: drafts & spam
def _to_questionnaire(at):
    _fill_client(at)
    at.button(key="nav_client_next").click().run()
    at.button(key="pt_inventory_pos").click().run()
    at.button(key="nav_pt_next").click().run()


def _walk_to_review(at):
    for _ in range(20):
        for _ in range(3):
            _fill_visible(at)
        at.button(key="nav_q_next").click().run()
        assert not at.exception, at.exception
        if at.subheader and at.subheader[0].value == "Review your answers":
            return
    raise AssertionError("never reached review")


def test_honeypot_field_rendered_on_client_step():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert any(t.label == "Leave this field empty" for t in at.text_input)


def test_honeypot_blocks_submission_end_to_end():
    at = AppTest.from_file(APP, default_timeout=60).run()
    next(t for t in at.text_input if t.label == "Leave this field empty").input("http://bot.example")
    _to_questionnaire(at)
    _walk_to_review(at)
    at.button(key="nav_submit").click().run()
    assert any("couldn't accept this submission" in e.value for e in at.error)
    assert not at.success


def test_draft_resumes_after_refresh(server_drafts):
    at = AppTest.from_file(APP, default_timeout=60).run()
    _fill_client(at)
    at.button(key="nav_client_next").click().run()
    token = at.query_params.get("resume")
    token = token[0] if isinstance(token, list) else token
    assert token, "resume token should be placed in the URL after step 1"
    at.button(key="pt_inventory_pos").click().run()
    at.button(key="nav_pt_next").click().run()
    next(r for r in at.radio if r.label.startswith("Barcode")).set_value("Generate").run()
    assert any(e.label.startswith("💾") for e in at.expander)

    # "refresh": a brand-new session opening the same URL
    fresh = AppTest.from_file(APP, default_timeout=60)
    fresh.query_params["resume"] = token
    fresh.run()
    assert not fresh.exception
    assert any("Welcome back" in i.value for i in fresh.info)
    assert next(r for r in fresh.radio if r.label.startswith("Barcode")).value == "Generate"
    fresh.button(key="nav_q_back").click().run()          # section A → project type
    fresh.button(key="nav_pt_back").click().run()         # → client information
    assert next(t for t in fresh.text_input if t.label.startswith("Business Name")).value == "Susan Beauty"


def test_unknown_resume_link_starts_fresh(server_drafts):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["resume"] = "Q" * 32
    at.run()
    assert any("expired" in i.value for i in at.info)
    assert at.subheader[0].value == "Client Information"
    assert "resume" not in at.query_params


def test_draft_deleted_after_submit(server_drafts):
    at = AppTest.from_file(APP, default_timeout=60).run()
    _to_questionnaire(at)
    token = at.query_params.get("resume")
    token = token[0] if isinstance(token, list) else token
    _walk_to_review(at)
    at.button(key="nav_submit").click().run()
    assert any("submitted" in s.value for s in at.success)
    assert "resume" not in at.query_params
    fresh = AppTest.from_file(APP, default_timeout=60)
    fresh.query_params["resume"] = token
    fresh.run()
    assert any("already" in i.value or "expired" in i.value for i in fresh.info)
