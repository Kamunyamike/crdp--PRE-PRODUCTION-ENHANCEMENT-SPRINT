"""Submission service, repository contract (SQLite), workflow, auth, exports."""
import io
import time

import pytest
from openpyxl import load_workbook

from crdp import exports
from crdp.engine.loader import parse_questionnaire
from crdp.services import DraftSubmission, SubmissionValidationError, WorkflowError
from crdp.services.auth import AdminSessionState, LoginThrottle, sha256_hex, verify_password
from crdp.services.repository import StatusConflict
from crdp.services.submission_service import safe_filename, sanitize
from tests.conftest import autofill


def make_draft(container, client_answers, draft_id="draft-1", overrides=None, project="inventory_pos"):
    pt = container.project_type(project)
    qn = container.questionnaires.get(pt.questionnaire)
    ext = {f"client.{k}": v for k, v in client_answers.items()}
    return DraftSubmission(draft_id, "sess-1", pt, container.client_questionnaire(), dict(client_answers), qn,
                           autofill(qn, ext, overrides))


@pytest.fixture
def submitted(container, client_answers):
    return container.submissions.submit(make_draft(container, client_answers))


def test_submit_persists_everything(container, submitted):
    sub = submitted.submission
    assert sub["reference_code"].startswith("CRDP-")
    assert sub["status"] == "New" and sub["questionnaire_version"] == 2  # catalog serves v2
    assert sub["contact_email"] == "susan@example.com"  # normalised
    assert set(submitted.reports) == {"pdf", "csv", "xlsx"}
    assert submitted.reports["pdf"].data.startswith(b"%PDF")
    repo = container.repo
    answers = repo.get_answers_for(sub["id"])
    assert len(answers) > 40
    files = repo.list_uploaded_files(sub["id"])
    assert files and repo.download(files[0]["storage_path"]) == b"a,b\n1,2\n"
    file_answer = next(a for a in answers if a["question_id"] == "supporting_documents")
    assert file_answer["answer_value"][0]["storage_path"] == next(
        f["storage_path"] for f in files if f["question_id"] == "supporting_documents")
    assert len(repo.list_generated_reports(sub["id"])) == 3
    assert [h["to_status"] for h in repo.status_history(sub["id"])] == ["New"]
    assert any(a["event_type"] == "submission.created" for a in repo.list_audit(sub["id"]))
    d = repo.get_definition(sub["definition_id"])
    assert d["questionnaire_key"] == "inventory_pos" and d["version"] == 2


def test_submit_is_idempotent(container, client_answers, submitted):
    again = container.submissions.submit(make_draft(container, client_answers))
    assert again.duplicate and again.submission["id"] == submitted.submission["id"]
    assert len(container.repo.list_submissions()) == 1


def test_submit_rejects_invalid(container, client_answers):
    bad = dict(client_answers, email="nope")
    with pytest.raises(SubmissionValidationError) as e:
        container.submissions.submit(make_draft(container, bad))
    assert "client" in e.value.errors
    draft = make_draft(container, client_answers)
    draft.answers.pop("product_types")
    with pytest.raises(SubmissionValidationError) as e:
        container.submissions.submit(draft)
    assert "products_inventory" in e.value.errors["questionnaire"]


def test_hidden_answers_pruned(container, client_answers):
    draft = make_draft(container, client_answers, overrides={"customer_credit_sales": "No"})
    draft.answers["track_customer_balances"] = "Yes"  # stale answer from before the switch
    res = container.submissions.submit(draft)
    ids = {a["question_id"] for a in container.repo.get_answers_for(res.submission["id"])}
    assert "track_customer_balances" not in ids


def test_fallback_questionnaire_for_other_project_types(container, client_answers):
    res = container.submissions.submit(make_draft(container, client_answers, "d-school", project="school_platform"))
    assert res.submission["project_type"] == "school_platform"
    assert res.submission["questionnaire_key"] == "custom_project"


def test_old_submissions_survive_questionnaire_changes(container, client_answers, submitted):
    """Exports use stored snapshots, so they don't depend on the YAML still existing."""
    sub = container.repo.get_submission(submitted.submission["id"])
    answers = container.repo.get_answers_for(sub["id"])
    rows = exports.submission_rows(sub, answers)
    assert any(r["Question Label"] == "Track Stock By Location" for r in rows)
    # rebuild the exact questionnaire version from its DB snapshot
    snap = container.repo.get_definition(sub["definition_id"])["definition"]
    assert parse_questionnaire(snap).question("product_types").label == "Product Types"


# ---------------------------------------------------------------------------- workflow
def test_workflow_transitions(container, submitted):
    sub = container.repo.get_submission(submitted.submission["id"])
    wf = container.workflow_service
    with pytest.raises(WorkflowError):
        wf.change_status(sub, "Proposal Generated", "", "admin")  # skipping steps
    sub = wf.change_status(sub, "Under Review", "Looks good", "Grace")
    sub = wf.change_status(sub, "Requirements Clarification Needed", "Ask about VAT", "Grace")
    sub = wf.change_status(sub, "Under Review", "", "Grace")
    hist = container.repo.status_history(sub["id"])
    assert [h["to_status"] for h in hist] == ["New", "Under Review", "Requirements Clarification Needed",
                                              "Under Review"]
    assert hist[1]["changed_by"] == "Grace" and hist[1]["note"] == "Looks good"


def test_status_conflict(container, submitted):
    stale = container.repo.get_submission(submitted.submission["id"])
    container.workflow_service.change_status(dict(stale), "Under Review", "", "A")
    with pytest.raises(StatusConflict):
        container.workflow_service.change_status(stale, "Closed", "", "B")


def test_workflow_config_complete(container):
    assert container.workflow.names == [
        "New", "Under Review", "Requirements Clarification Needed", "Approved For Estimation",
        "Architecture Review Complete", "Proposal Generated", "Closed"]


# ---------------------------------------------------------------------------- exports
REQUIRED = ["Project Type", "Questionnaire Version", "Question ID", "Question Label", "Section", "Answer",
            "Submission Date"]


def test_csv_export(container, submitted):
    text = submitted.reports["csv"].data.decode("utf-8-sig")
    header = text.splitlines()[0]
    for col in REQUIRED:
        assert col in header
    assert "Client Information" in text and "Inventory & POS Management System" in text


def test_excel_export(container, submitted):
    wb = load_workbook(io.BytesIO(submitted.reports["xlsx"].data))
    assert wb.sheetnames == ["Summary", "Responses"]
    header = [c.value for c in wb["Responses"][1]]
    for col in REQUIRED:
        assert col in header


def test_export_all(container, client_answers, submitted):
    container.submissions.submit(make_draft(container, client_answers, "draft-2"))
    container.submissions.submit(make_draft(container, client_answers, "draft-3", project="ecommerce"))
    subs = container.repo.list_submissions()
    answers = container.repo.get_answers([s["id"] for s in subs])
    wb = load_workbook(io.BytesIO(exports.all_excel(subs, answers)))
    assert wb.sheetnames[:2] == ["Submissions", "Responses"]
    assert {"Wide - inventory_pos", "Wide - custom_project"} <= set(wb.sheetnames)
    assert wb["Submissions"].max_row == 4
    assert wb["Wide - inventory_pos"].max_row == 3
    assert exports.all_csv(subs, answers).count(b"\n") > 100


def test_formula_injection_neutralised():
    from crdp.exports.tabular import _safe_cell
    assert _safe_cell("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    assert _safe_cell("normal") == "normal"


def test_filters(container, client_answers, submitted):
    from crdp.services import SubmissionFilters
    r = container.repo
    assert len(r.list_submissions(SubmissionFilters(search="susan"))) == 1
    assert len(r.list_submissions(SubmissionFilters(search="nobody"))) == 0
    assert len(r.list_submissions(SubmissionFilters(statuses=["Closed"]))) == 0
    assert len(r.list_submissions(SubmissionFilters(project_types=["inventory_pos"]))) == 1


# ---------------------------------------------------------------------------- security helpers
def test_password_verification(settings):
    assert verify_password("correct horse battery", settings)
    assert not verify_password("wrong", settings)
    settings.admin_password_sha256 = sha256_hex("hashed-secret-123")
    assert verify_password("hashed-secret-123", settings)
    assert not verify_password("correct horse battery", settings)  # hash takes precedence
    assert not verify_password("", settings)


def test_login_throttle():
    t = LoginThrottle(max_attempts=3, lockout_minutes=1)
    now = time.time()
    for _ in range(3):
        t.record_failure(now)
    assert t.is_locked(now + 1) > 0
    assert t.is_locked(now + 61) == 0


def test_session_timeout():
    s = AdminSessionState()
    s.login("Grace", now=1000)
    assert not s.is_expired(30, now=1000 + 29 * 60)
    assert s.is_expired(30, now=1000 + 31 * 60)


def test_sanitize_and_filenames():
    assert sanitize("ab\x00c\x07 ") == "abc"
    assert sanitize({"k": ["\x1bx"]}) == {"k": ["x"]}
    assert safe_filename("../../etc/passwd") == "etc_passwd"
    assert safe_filename("Résumé final (2).PDF") == "Resume_final_2_.PDF"


def test_sqlite_storage_path_traversal_blocked(container):
    from crdp.services import RepositoryError
    with pytest.raises(RepositoryError):
        container.repo.upload("../../outside.txt", b"x")


def test_payload_is_strict_json(container, client_answers, monkeypatch):
    """The Supabase RPC sends the payload as JSON with no custom encoder — no dates, bytes, etc."""
    import json
    captured = {}
    real = container.repo.create_submission

    def spy(payload):
        captured["json"] = json.dumps(payload)  # raises TypeError on non-JSON types
        return real(payload)

    monkeypatch.setattr(container.repo, "create_submission", spy)
    container.submissions.submit(make_draft(container, client_answers, "json-check"))
    assert '"opening_time"' in captured["json"] and "data" not in json.loads(captured["json"])["answers"][0]
