"""Pre-production enhancement sprint: Inventory v2 questions (exact spec), browser drafts
(save / resume / discard), honeypot, rate limiting, duplicate-submission protection."""
import datetime as dt
import json
import sqlite3
import threading
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from crdp.config import Settings, load_settings
from crdp.engine import validate_question, visibility_map
from crdp.services import DraftState, DraftSubmission, SpamRejected, SubmissionThrottle, SubmissionThrottled
from crdp.services.drafts import MAX_BROWSER_DRAFT_BYTES, parse_browser_draft, payload_from_state
from tests.conftest import autofill

APP = str(Path(__file__).resolve().parent.parent / "views" / "portal_page.py")


# ============================================================================ v2: exact spec wording
def test_costing_method_question(inventory_v2):
    q = inventory_v2.question("inventory_costing_method")
    assert q.label == "How should inventory cost be calculated?"
    assert q.options == ["FIFO (First In First Out)", "Weighted Average Cost", "Not Sure (Recommend For Me)"]
    assert q.required and q.section_id == "products_inventory"          # Inventory section
    assert validate_question(q, "FIFO") and not validate_question(q, "Weighted Average Cost")


def test_timezone_question(inventory_v2):
    q = inventory_v2.question("business_timezone")
    assert q.label == "What time zone does your business operate in?"
    assert q.options == ["Africa/Nairobi", "UTC", "Other"] and q.allow_other
    assert validate_question(q, "Other", "") == ["Please specify 'Other'."]
    assert not validate_question(q, "Other", "Africa/Kampala") and not validate_question(q, "UTC")


def test_discount_limits_per_role(inventory_v2):
    q = inventory_v2.question("role_discount_limits")
    assert q.label == "Should different staff roles have different discount limits?" and q.options == ["Yes", "No"]
    roles = ["owner_max_discount", "manager_max_discount", "sales_staff_max_discount"]
    _, vis = visibility_map(inventory_v2, {"discount_permissions": "All Sales Staff", "role_discount_limits": "Yes"})
    assert all(vis[r] for r in roles)
    _, vis = visibility_map(inventory_v2, {"discount_permissions": "All Sales Staff", "role_discount_limits": "No"})
    assert not any(vis[r] for r in roles)
    _, vis = visibility_map(inventory_v2, {"discount_permissions": "No Discounts", "role_discount_limits": "Yes"})
    assert not vis["role_discount_limits"] and not any(vis[r] for r in roles)
    for r in roles:
        rq = inventory_v2.question(r)
        assert validate_question(rq, -1) and validate_question(rq, 101)
        assert not validate_question(rq, 0) and not validate_question(rq, 100) and not validate_question(rq, 12.5)
        assert validate_question(rq, None) == ["This question is required."]


def test_vat_exemption_questions(inventory_v2):
    q = inventory_v2.question("vat_exemptions")
    assert q.label == "Do some products qualify for VAT exemption?" and q.options == ["Yes", "No", "Not Sure"]
    assert inventory_v2.question("vat_exempt_products").label == "Describe the VAT-exempt products or categories."
    assert inventory_v2.question("vat_exempt_products").effective_type == "textarea"
    _, vis = visibility_map(inventory_v2, {"tax_handling": "VAT Required", "vat_exemptions": "Yes"})
    assert vis["vat_exempt_products"]
    for ans in ("No", "Not Sure"):
        _, vis = visibility_map(inventory_v2, {"tax_handling": "VAT Required", "vat_exemptions": ans})
        assert not vis["vat_exempt_products"]


def test_vat_rate_questions(inventory_v2):
    q = inventory_v2.question("vat_rates")
    assert q.label == "What VAT rate(s) apply to your business?"
    assert q.options == ["16%", "0%", "Mixed Rates", "Not Sure"]
    _, vis = visibility_map(inventory_v2, {"tax_handling": "VAT Required", "vat_rates": "Mixed Rates"})
    assert vis["vat_rates_mixed_details"]
    assert inventory_v2.question("vat_rates_mixed_details").effective_type == "textarea"
    _, vis = visibility_map(inventory_v2, {"tax_handling": "VAT Required", "vat_rates": "16%"})
    assert not vis["vat_rates_mixed_details"]


def test_vat_questions_hidden_for_no_tax(inventory_v2):
    _, vis = visibility_map(inventory_v2, {"tax_handling": "No Tax", "vat_rates": "Mixed Rates", "vat_exemptions": "Yes"})
    assert not any(vis[k] for k in ("vat_rates", "vat_rates_mixed_details", "vat_exemptions", "vat_exempt_products"))
    _, vis = visibility_map(inventory_v2, {"tax_handling": "Not Sure"})
    assert vis["vat_rates"] and vis["vat_exemptions"]


def test_new_answers_stored_explicitly(container, client_answers):
    """Selected values are stored verbatim in submission_answers."""
    pt = container.project_type("inventory_pos")
    qn = container.questionnaires.get(pt.questionnaire)
    ans = autofill(qn, {f"client.{k}": v for k, v in client_answers.items()}, {
        "inventory_costing_method": "FIFO (First In First Out)", "business_timezone": "Other",
        "business_timezone__other": "Africa/Kampala", "tax_handling": "VAT Required", "vat_rates": "Mixed Rates",
        "vat_rates_mixed_details": "16% general, 0% supplements", "vat_exemptions": "Yes",
        "vat_exempt_products": "Medical devices", "discount_permissions": "All Sales Staff",
        "role_discount_limits": "Yes", "owner_max_discount": 30, "manager_max_discount": 15,
        "sales_staff_max_discount": 5})
    sub = container.submissions.submit(DraftSubmission("exp", "s", pt, container.client_questionnaire(),
                                                       client_answers, qn, ans)).submission
    stored = {a["question_id"]: a for a in container.repo.get_answers_for(sub["id"])}
    assert stored["inventory_costing_method"]["answer_value"] == "FIFO (First In First Out)"
    assert stored["business_timezone"]["answer_text"] == "Other: Africa/Kampala"
    assert stored["vat_rates"]["answer_value"] == "Mixed Rates"
    assert stored["vat_exempt_products"]["answer_value"] == "Medical devices"
    assert [stored[k]["answer_value"] for k in ("owner_max_discount", "manager_max_discount",
                                                 "sales_staff_max_discount")] == [30, 15, 5]
    assert sub["questionnaire_version"] == 2


# ============================================================================ browser draft payload
def _payload(container, client_answers, **kw):
    state = DraftState(step=3, section_idx=2, project_type="inventory_pos", draft_id="d-9",
                       client=client_answers, answers={"inventory_pos": {"product_types": ["Beauty"]}},
                       versions={"inventory_pos": 2})
    p = payload_from_state(state, kw.pop("retention", 30))
    p.update(kw)
    return json.dumps(p, default=str)


def test_browser_draft_roundtrip(container, client_answers):
    ds = parse_browser_draft(_payload(container, client_answers), container.current_questionnaire_for_key,
                             container.client_questionnaire())
    assert (ds.step, ds.section_idx, ds.draft_id) == (3, 2, "d-9")
    assert ds.client["opening_time"] == dt.time(8) and ds.answers["inventory_pos"]["product_types"] == ["Beauty"]


@pytest.mark.parametrize("raw", [
    None, 42, "", "not json", "[]", json.dumps({"schema": "other/9"}),
    "x" * (MAX_BROWSER_DRAFT_BYTES + 1),
])
def test_browser_draft_rejects_untrusted_input(container, raw):
    assert parse_browser_draft(raw, container.current_questionnaire_for_key) is None


def test_browser_draft_expired_rejected(container, client_answers):
    assert parse_browser_draft(_payload(container, client_answers, retention=-1)) is None


def test_browser_draft_tampered_values_dropped(container, client_answers):
    raw = json.loads(_payload(container, client_answers))
    raw["client"]["team_size"] = "<script>alert(1)</script>"            # not an allowed option
    raw["answers"]["inventory_pos"]["barcode_requirements"] = "Teleport"  # not an allowed option
    raw["answers"]["unknown_questionnaire"] = {"x": 1}                    # not in the catalog
    ds = parse_browser_draft(json.dumps(raw), container.current_questionnaire_for_key,
                             container.client_questionnaire())
    assert "team_size" not in ds.client and "barcode_requirements" not in ds.answers["inventory_pos"]
    assert "unknown_questionnaire" not in ds.answers
    assert ds.client["business_name"] == "Susan Beauty"


def test_settings_draft_storage(monkeypatch):
    assert Settings().draft_storage == "browser"
    monkeypatch.setenv("DRAFT_STORAGE", "nonsense")
    assert load_settings().draft_storage == "browser"
    monkeypatch.setenv("DRAFT_STORAGE", "off")
    assert load_settings().draft_storage == "off"


# ============================================================================ spam & duplicates
def test_rate_limit_default_is_five_per_hour_per_client():
    s = Settings()
    assert s.throttle_per_client_per_hour == 5
    t = SubmissionThrottle(s.throttle_per_client_per_hour, s.throttle_global_per_hour)
    for _ in range(5):
        assert t.retry_after("session-A") == 0
        t.record("session-A")
    assert t.retry_after("session-A") > 0 and t.retry_after("session-B") == 0


def test_rate_limit_enforced_through_service(container, client_answers):
    container.submissions.throttle = SubmissionThrottle(per_client_per_hour=5, global_per_hour=100)
    pt = container.project_type("inventory_pos")
    qn = container.questionnaires.get(pt.questionnaire)
    for i in range(5):
        ca = dict(client_answers, email=f"u{i}@x.co")
        container.submissions.submit(DraftSubmission(f"r{i}", "s", pt, container.client_questionnaire(), ca, qn,
                                                     autofill(qn, {}), client_key="sess-1"))
    with pytest.raises(SubmissionThrottled):
        ca = dict(client_answers, email="u9@x.co")
        container.submissions.submit(DraftSubmission("r9", "s", pt, container.client_questionnaire(), ca, qn,
                                                     autofill(qn, {}), client_key="sess-1"))


def test_honeypot_rejected_and_logged(container, client_answers, caplog):
    pt = container.project_type("inventory_pos")
    qn = container.questionnaires.get(pt.questionnaire)
    with pytest.raises(SpamRejected):
        container.submissions.submit(DraftSubmission("hp", "s", pt, container.client_questionnaire(), client_answers,
                                                     qn, autofill(qn, {}), honeypot="I am a bot"))
    assert container.repo.list_submissions() == []
    assert any(a["event_type"] == "spam.honeypot" for a in container.repo.list_audit())
    assert any("honeypot" in r.getMessage() for r in caplog.records)


def test_double_click_creates_one_submission(container, client_answers):
    """Two simultaneous submits of the same draft (a double-click) produce exactly one submission."""
    pt = container.project_type("inventory_pos")
    qn = container.questionnaires.get(pt.questionnaire)
    answers = autofill(qn, {f"client.{k}": v for k, v in client_answers.items()})
    results, errors = [], []

    def go():
        try:
            results.append(container.submissions.submit(DraftSubmission(
                "same-click", "s", pt, container.client_questionnaire(), client_answers, qn, dict(answers))))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    assert len({r.submission["id"] for r in results}) == 1
    assert len(container.repo.list_submissions()) == 1


# ============================================================================ UI: draft save / resume / discard
@pytest.fixture
def app_env(tmp_path, monkeypatch):
    db = tmp_path / "app.sqlite3"
    monkeypatch.setenv("DATA_BACKEND", "sqlite")
    monkeypatch.setenv("SQLITE_PATH", str(db))
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("ADMIN_PASSWORD", "x" * 16)
    monkeypatch.setenv("CRDP_FAKE_BROWSER_STORAGE", "1")
    monkeypatch.delenv("DRAFT_STORAGE", raising=False)
    from crdp.ui import browser_storage
    browser_storage.fake_store_clear()
    st.cache_resource.clear()
    yield db
    st.cache_resource.clear()
    browser_storage.fake_store_clear()


def _start(at):
    from tests.test_app import _fill_client
    _fill_client(at)
    at.button(key="nav_client_next").click().run()
    at.button(key="pt_inventory_pos").click().run()
    at.button(key="nav_pt_next").click().run()
    next(r for r in at.radio if r.label.startswith("Barcode")).set_value("Generate").run()


def _db_counts(db):
    con = sqlite3.connect(db)
    try:
        return tuple(con.execute(f"select count(*) from {t}").fetchone()[0]
                     for t in ("submissions", "submission_drafts"))
    finally:
        con.close()


def test_draft_saved_in_browser_not_database(app_env):
    from crdp.ui import browser_storage
    at = AppTest.from_file(APP, default_timeout=60).run()
    _start(at)
    stored = json.loads(browser_storage.fake_store_get())
    assert stored["schema"] == "crdp-draft/1"
    assert stored["client"]["business_name"] == "Susan Beauty"
    assert stored["answers"]["inventory_pos"]["barcode_requirements"] == "Generate"
    assert _db_counts(app_env) == (0, 0)          # nothing written server-side while drafting
    assert "resume" not in at.query_params         # no server resume link in browser mode


def test_resume_previous_draft(app_env):
    at = AppTest.from_file(APP, default_timeout=60).run()
    _start(at)
    revisit = AppTest.from_file(APP, default_timeout=60).run()   # new session, same browser
    assert any("unfinished draft" in m.value for m in revisit.markdown)
    labels = [b.label for b in revisit.button]
    assert "Resume Previous Draft" in labels and "Discard Draft" in labels
    revisit.button(key="ls_resume").click().run()
    assert not revisit.exception
    assert any("Welcome back" in i.value for i in revisit.info)
    assert next(r for r in revisit.radio if r.label.startswith("Barcode")).value == "Generate"


def test_discard_draft(app_env):
    from crdp.ui import browser_storage
    at = AppTest.from_file(APP, default_timeout=60).run()
    _start(at)
    revisit = AppTest.from_file(APP, default_timeout=60).run()
    revisit.button(key="ls_discard").click().run()
    assert browser_storage.fake_store_get() is None
    assert any("discarded" in i.value for i in revisit.info)
    assert revisit.subheader[0].value == "Client Information"
    assert next(t for t in revisit.text_input if t.label.startswith("Business Name")).value == ""
    again = AppTest.from_file(APP, default_timeout=60).run()
    assert not any("unfinished draft" in m.value for m in again.markdown)


def test_discard_inline_while_filling(app_env):
    from crdp.ui import browser_storage
    at = AppTest.from_file(APP, default_timeout=60).run()
    _start(at)
    at.button(key="ls_discard_inline").click().run()
    assert browser_storage.fake_store_get() is None
    assert at.subheader[0].value == "Client Information"


def test_browser_draft_cleared_after_submit(app_env):
    from crdp.ui import browser_storage
    from tests.test_app import _to_questionnaire, _walk_to_review
    at = AppTest.from_file(APP, default_timeout=60).run()
    _to_questionnaire(at)
    assert browser_storage.fake_store_get()
    _walk_to_review(at)
    at.button(key="nav_submit").click().run()
    assert any("submitted" in s.value for s in at.success)
    assert browser_storage.fake_store_get() is None
    assert _db_counts(app_env) == (1, 0)
    revisit = AppTest.from_file(APP, default_timeout=60).run()
    assert not any("unfinished draft" in m.value for m in revisit.markdown)


def test_corrupt_browser_draft_is_ignored_and_removed(app_env):
    from crdp.ui import browser_storage
    browser_storage._FAKE_STORE[browser_storage.STORAGE_KEY] = "{not valid json"
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert not any("unfinished draft" in m.value for m in at.markdown)
    assert browser_storage.fake_store_get() is None  # removed straight away, no interaction needed
