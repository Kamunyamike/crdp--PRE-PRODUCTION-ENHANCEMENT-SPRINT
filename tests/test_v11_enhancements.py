"""v1.1 pre-deployment enhancement pass: questionnaire v2 + versioning, drafts, spam protection."""
import datetime as dt
import io
import json
import time

import pytest
from openpyxl import load_workbook

from crdp import exports
from crdp.config import QUESTIONNAIRE_DIR
from crdp.engine import load_catalog, load_questionnaire, validate_question, visibility_map
from crdp.engine.loader import parse_questionnaire
from crdp.services import (
    DraftState,
    DraftSubmission,
    SpamRejected,
    SubmissionThrottle,
    SubmissionThrottled,
)
from crdp.services.drafts import decode_answers, encode_answers, migrate_answers, new_token, token_hash
from tests.conftest import autofill


def draft_for(container, client_answers, draft_id, qn=None, overrides=None, **kw):
    pt = container.project_type("inventory_pos")
    qn = qn or container.questionnaires.get(pt.questionnaire)
    ext = {f"client.{k}": v for k, v in client_answers.items()}
    return DraftSubmission(draft_id, "sess", pt, container.client_questionnaire(), dict(client_answers), qn,
                           autofill(qn, ext, overrides), **kw)


# ============================================================================ questionnaire v2
def test_catalog_serves_v2_and_v1_is_kept():
    types, _ = load_catalog(QUESTIONNAIRE_DIR)
    inv = next(t for t in types if t.key == "inventory_pos")
    assert inv.questionnaire == "inventory_pos_v2.yaml"
    assert (QUESTIONNAIRE_DIR / "inventory_pos_v1.yaml").exists()
    assert load_questionnaire(QUESTIONNAIRE_DIR / "inventory_pos_v1.yaml").version == 1


def test_v2_has_the_five_requested_questions(inventory_v2):
    q = inventory_v2.question
    assert q("inventory_costing_method").options == ["FIFO", "Weighted Average", "Not Sure"]
    assert q("business_timezone").options == ["Africa/Nairobi", "Other"] and q("business_timezone").allow_other
    assert q("discount_limits_by_role").rows == ["Owner", "Manager", "Sales Staff"]
    assert q("vat_exemptions").type == "radio"
    assert "16% (standard rate)" in q("applicable_vat_rates").options
    assert inventory_v2.version == 2 and inventory_v2.key == "inventory_pos"


def test_v2_changes_against_v1(inventory, inventory_v2):
    v1 = {x.id for x in inventory.questions()}
    v2 = {x.id for x in inventory_v2.questions()}
    assert v2 - v1 == {"inventory_costing_method", "business_timezone", "discount_limits_by_role",
                       "applicable_vat_rates", "vat_exemptions", "vat_exempt_products"}
    assert v1 - v2 == {"stock_cost_method", "vat_rate"}  # replaced, see YAML header
    for sec in "ABCDEFGHIJKLM":
        assert any(s.title.startswith(f"{sec}.") for s in inventory_v2.sections)


def test_v2_vat_logic(inventory_v2):
    _, vis = visibility_map(inventory_v2, {"tax_handling": "No Tax"})
    assert not any(vis[k] for k in ("applicable_vat_rates", "vat_exemptions", "vat_exempt_products"))
    _, vis = visibility_map(inventory_v2, {"tax_handling": "VAT Required",
                                           "vat_exemptions": "No, all products are VAT-able"})
    assert vis["applicable_vat_rates"] and vis["vat_exemptions"] and not vis["vat_exempt_products"]
    _, vis = visibility_map(inventory_v2, {"tax_handling": "VAT Required",
                                           "vat_exemptions": "Yes, some products are zero-rated"})
    assert vis["vat_exempt_products"]


def test_v2_discount_limits_logic(inventory_v2):
    for perm, shown in [("No Discounts", False), ("Owner Only", False), ("Owner & Manager", True),
                        ("All Sales Staff", True)]:
        _, vis = visibility_map(inventory_v2, {"discount_permissions": perm})
        assert vis["discount_limits_by_role"] is shown, perm
    q = inventory_v2.question("discount_limits_by_role")
    assert validate_question(q, {"Owner": "Up to the Maximum", "Manager": "Up to 10%", "Sales Staff": None})
    assert not validate_question(q, {"Owner": "Up to the Maximum", "Manager": "Up to 10%",
                                     "Sales Staff": "Not Allowed"})


def test_v2_timezone_other_requires_value(inventory_v2):
    q = inventory_v2.question("business_timezone")
    assert validate_question(q, "Other", "") == ["Please specify 'Other'."]
    assert not validate_question(q, "Other", "Africa/Kampala")
    assert not validate_question(q, "Africa/Nairobi")


# ============================================================================ versioning
def test_v1_submissions_remain_readable_after_v2_release(container, client_answers, inventory):
    """A submission made on v1 (before the catalog moved) must still render, export and rebuild."""
    v1_sub = container.submissions.submit(draft_for(container, client_answers, "old-v1", qn=inventory)).submission
    v2_sub = container.submissions.submit(draft_for(container, client_answers, "new-v2")).submission
    assert (v1_sub["questionnaire_version"], v2_sub["questionnaire_version"]) == (1, 2)

    repo = container.repo
    v1_answers = repo.get_answers_for(v1_sub["id"])
    labels = {a["question_label"] for a in v1_answers}
    assert "Stock Cost Calculation" in labels and "Inventory Costing Method" not in labels
    rows = exports.submission_rows(repo.get_submission(v1_sub["id"]), v1_answers)
    assert {r["Questionnaire Version"] for r in rows} == {"V1"}
    assert exports.submission_pdf(repo.get_submission(v1_sub["id"]), v1_answers).startswith(b"%PDF")

    # the exact v1 definition is rebuilt from its stored snapshot, independent of the YAML files
    snap = repo.get_definition(v1_sub["definition_id"])["definition"]
    rebuilt = parse_questionnaire(snap)
    assert rebuilt.version == 1 and rebuilt.question("stock_cost_method").label == "Stock Cost Calculation"
    assert repo.get_definition(v2_sub["definition_id"])["version"] == 2

    # export-all mixes versions; every row says which version it came from
    subs = repo.list_submissions()
    wb = load_workbook(io.BytesIO(exports.all_excel(subs, repo.get_answers([s["id"] for s in subs]))))
    wide = wb["Wide - inventory_pos"]
    header = [c.value for c in wide[1]]
    versions = {row[header.index("Questionnaire Version")] for row in wide.iter_rows(min_row=2, values_only=True)}
    assert versions == {"V1", "V2"}
    assert any("[stock_cost_method]" in str(h) for h in header)
    assert any("[inventory_costing_method]" in str(h) for h in header)


# ============================================================================ drafts
def test_draft_encoding_roundtrip_drops_files():
    ans = {"d": dt.date(2027, 3, 1), "t": dt.time(8, 30), "x": ["a"], "m": {"Owner": "Up to 5%"},
           "f": [{"name": "a.csv", "size": 3, "type": "text/csv", "data": b"abc"}]}
    enc = encode_answers(ans)
    json.dumps(enc)  # JSON-safe
    assert "f" not in enc
    dec = decode_answers(enc)
    assert dec == {k: v for k, v in ans.items() if k != "f"}


def test_draft_save_load_delete(container, client_answers):
    token = new_token()
    state = DraftState(step=3, section_idx=4, project_type="inventory_pos", draft_id="d-1",
                       client=client_answers, answers={"inventory_pos": {"product_types": ["Beauty"]}},
                       versions={"inventory_pos": 2})
    container.drafts.save(token, state, "inventory_pos")
    loaded = container.drafts.load(token, container.current_questionnaire_for_key)
    assert (loaded.step, loaded.section_idx, loaded.draft_id) == (3, 4, "d-1")
    assert loaded.client["opening_time"] == dt.time(8)
    assert loaded.answers["inventory_pos"]["product_types"] == ["Beauty"]
    container.drafts.delete(token)
    assert container.drafts.load(token) is None


def test_draft_token_is_never_stored(container, client_answers):
    token = new_token()
    container.drafts.save(token, DraftState(2, 0, None, "d", client_answers, {}), None)
    dump = json.dumps([dict(r) for r in container.repo._conn.execute("select * from submission_drafts").fetchall()], default=str)
    assert token not in dump and token_hash(token) in dump


def test_draft_rejects_malformed_tokens(container):
    for bad in ["", "short", "x" * 200, "../../etc/passwd", "a b c d e f g h i j k l m n o p"]:
        assert container.drafts.load(bad) is None


def test_expired_draft_not_returned(container, client_answers):
    container.drafts.retention_days = -1
    token = new_token()
    container.drafts.save(token, DraftState(2, 0, None, "d", client_answers, {}), None)
    assert container.drafts.load(token) is None
    assert container.drafts.purge_expired() == 1


def test_v1_draft_migrates_to_v2(container, client_answers, inventory):
    """A draft started on v1 and resumed after v2's release keeps only still-valid answers."""
    old = {"product_types": ["Beauty"], "stock_cost_method": "Use Average Purchase Cost",
           "tax_handling": "VAT Required", "vat_rate": 16, "barcode_requirements": "Generate"}
    token = new_token()
    container.drafts.save(token, DraftState(3, 6, "inventory_pos", "d", client_answers,
                                            {"inventory_pos": old}, {"inventory_pos": 1}), "inventory_pos")
    loaded = container.drafts.load(token, container.current_questionnaire_for_key)
    assert loaded.answers["inventory_pos"] == {"product_types": ["Beauty"], "tax_handling": "VAT Required",
                                               "barcode_requirements": "Generate"}
    assert sorted(loaded.dropped) == ["stock_cost_method", "vat_rate"]
    assert loaded.versions["inventory_pos"] == 2


def test_migrate_drops_values_no_longer_valid(inventory_v2):
    kept, dropped = migrate_answers({"payment_methods": ["Cash", "Cheque"], "split_payments": "Yes"}, 1,
                                    inventory_v2)
    assert kept == {"split_payments": "Yes"} and dropped == ["payment_methods"]


def test_submission_from_resumed_draft_is_idempotent(container, client_answers):
    a = container.submissions.submit(draft_for(container, client_answers, "same-draft"))
    b = container.submissions.submit(draft_for(container, client_answers, "same-draft"))
    assert b.duplicate and a.submission["id"] == b.submission["id"]


# ============================================================================ spam protection
def test_honeypot_rejects_and_stores_nothing(container, client_answers):
    with pytest.raises(SpamRejected):
        container.submissions.submit(draft_for(container, client_answers, "bot", honeypot="http://spam.example"))
    assert container.repo.list_submissions() == []
    assert any(a["event_type"] == "spam.honeypot" for a in container.repo.list_audit())


def test_per_client_throttle(container, client_answers):
    container.submissions.throttle = SubmissionThrottle(per_client_per_hour=2, global_per_hour=100)
    for i in range(2):
        container.submissions.submit(draft_for(container, dict(client_answers, email=f"a{i}@x.co"), f"c{i}",
                                               client_key="ip-1"))
    with pytest.raises(SubmissionThrottled) as e:
        container.submissions.submit(draft_for(container, dict(client_answers, email="a9@x.co"), "c9",
                                               client_key="ip-1"))
    assert e.value.retry_after_seconds > 60
    # another client is unaffected
    container.submissions.submit(draft_for(container, dict(client_answers, email="b@x.co"), "d1", client_key="ip-2"))
    assert any(a["event_type"] == "spam.throttled" for a in container.repo.list_audit())


def test_global_throttle(container, client_answers):
    container.submissions.throttle = SubmissionThrottle(per_client_per_hour=100, global_per_hour=2)
    for i in range(2):
        container.submissions.submit(draft_for(container, dict(client_answers, email=f"g{i}@x.co"), f"g{i}",
                                               client_key=f"ip-{i}"))
    with pytest.raises(SubmissionThrottled):
        container.submissions.submit(draft_for(container, dict(client_answers, email="g9@x.co"), "g9",
                                               client_key="ip-9"))


def test_per_email_daily_limit(container, client_answers, settings):
    settings.throttle_per_email_per_day = 2
    for i in range(2):
        container.submissions.submit(draft_for(container, client_answers, f"e{i}", client_key=f"ip-{i}"))
    with pytest.raises(SubmissionThrottled):
        container.submissions.submit(draft_for(container, dict(client_answers, email="SUSAN@example.com"), "e9",
                                               client_key="ip-9"))


def test_retry_of_saved_submission_is_never_throttled(container, client_answers):
    container.submissions.throttle = SubmissionThrottle(per_client_per_hour=1, global_per_hour=100)
    first = container.submissions.submit(draft_for(container, client_answers, "r1", client_key="ip-1"))
    again = container.submissions.submit(draft_for(container, client_answers, "r1", client_key="ip-1"))
    assert again.duplicate and again.submission["id"] == first.submission["id"]


def test_throttle_window_slides():
    t = SubmissionThrottle(per_client_per_hour=1, global_per_hour=100)
    now = time.time()
    t.record("k", now)
    assert t.retry_after("k", now + 10) > 0
    assert t.retry_after("k", now + 3601) == 0


def test_client_identity_only_trusts_public_ips(monkeypatch):
    import crdp.ui.common as common

    class Ctx:
        def __init__(self, fwd, ip):
            self.headers, self.ip_address = {"X-Forwarded-For": fwd} if fwd else {}, ip

    monkeypatch.setattr(common, "session_id", lambda: "sess-123")
    for fwd, ip, expected in [("41.90.64.10, 10.0.0.2", "10.0.0.2", "X-Forwarded-For"),
                              (None, "102.68.1.5", "socket IP"),
                              ("10.0.0.7", "127.0.0.1", "browser session"),
                              ("not-an-ip", None, "browser session")]:
        monkeypatch.setattr(common.st, "context", Ctx(fwd, ip))
        key, source = common.client_identity()
        assert source.startswith(expected), (fwd, ip, source)
        assert len(key) == 16 and "41.90" not in key
