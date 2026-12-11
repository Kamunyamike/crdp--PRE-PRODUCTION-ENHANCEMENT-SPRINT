"""Regression tests for defects found in the production-readiness audit
(docs/review/DESIGN_REVIEW_PACK.md: SEC-01, QA-01, DB-01)."""
from types import SimpleNamespace

from crdp.engine import validate_question
from crdp.services.repository import SubmissionFilters, SupabaseRepository


# ---------------------------------------------------------------------------- DB-01
class FakeQuery:
    """Mimics postgrest-py's builder and Supabase's silent 1000-row cap."""

    MAX_ROWS = 1000

    def __init__(self, rows):
        self.rows, self._offset, self._limit, self.calls = rows, 0, None, 0

    def select(self, *_):
        return self

    def in_(self, col, values):
        self.rows = [r for r in self.rows if r[col] in values]
        return self

    def order(self, *_a, **_k):
        return self

    def range(self, start, end):
        self._offset, self._limit = start, end - start + 1
        return self

    def execute(self):
        limit = min(self._limit or self.MAX_ROWS, self.MAX_ROWS)
        return SimpleNamespace(data=self.rows[self._offset:self._offset + limit])


class FakeClient:
    def __init__(self, tables):
        self.tables = tables

    def table(self, name):
        return FakeQuery(list(self.tables[name]))


def test_get_answers_not_truncated_at_max_rows():
    answers = [{"id": i, "submission_id": f"s{i % 40}", "position": i} for i in range(2600)]
    repo = SupabaseRepository("u", "k", "b", client=FakeClient({"submission_answers": answers}))
    got = repo.get_answers([f"s{i}" for i in range(40)])
    assert len(got) == 2600


def test_list_submissions_paginates_and_respects_limit():
    subs = [{"id": str(i), "submitted_at": str(i), "project_type": "x", "status": "New"} for i in range(2500)]
    repo = SupabaseRepository("u", "k", "b", client=FakeClient({"submissions": subs}))
    assert len(repo.list_submissions(SubmissionFilters(limit=5000))) == 2500
    assert len(repo.list_submissions(SubmissionFilters(limit=1200))) == 1200


# ---------------------------------------------------------------------------- QA-01
def test_required_matrix_needs_every_row(inventory):
    q = inventory.question("module_priorities")
    assert validate_question(q, {"Dashboard": "Must Have", "Sales/POS": None})
    assert not validate_question(q, {"Dashboard": "Must Have", "Sales/POS": "Should Have"})


# ---------------------------------------------------------------------------- SEC-01
def test_badge_escapes_html():
    from crdp.ui.common import badge
    html = badge("<img src=x onerror=alert(1)>", "#fff")
    assert "<img" not in html and "&lt;img" in html


def test_admin_detail_escapes_client_text(container, client_answers):
    """Client-controlled business name and file names must not reach the admin DOM as HTML."""
    import inspect

    from crdp.ui import admin
    src = inspect.getsource(admin._detail)
    assert "escape(str(sub.get('business_name')" in src
    assert "escape(str(f['original_name']))" in src


# ---------------------------------------------------------------------------- EXP-01
def test_phone_numbers_not_prefixed_but_formulas_are():
    from crdp.exports.tabular import _safe_cell
    assert _safe_cell("+254 712 345678") == "+254 712 345678"
    assert _safe_cell("-5") == "-5"
    assert _safe_cell("=1+1") == "'=1+1"
    assert _safe_cell("+cmd|' /C calc'!A0") == "'+cmd|' /C calc'!A0"
    assert _safe_cell("@SUM(A1)") == "'@SUM(A1)"


def test_excel_stores_formula_text_as_text_not_formula():
    import io

    from openpyxl import load_workbook

    from crdp.exports.tabular import submission_excel
    sub = {"id": "1", "reference_code": "R", "business_name": "=HYPERLINK(\"http://evil\",\"x\")",
           "project_type": "p", "questionnaire_key": "k", "questionnaire_version": 1, "status": "New",
           "submitted_at": "2026-01-01T00:00:00+00:00",
           "client_info": [{"question_id": "phone", "question_label": "Phone", "answer_text": "+254 712 345678"}]}
    wb = load_workbook(io.BytesIO(submission_excel(sub, [])))
    cells = {c.value: c.data_type for row in wb["Summary"].iter_rows() for c in row if c.value}
    assert cells['=HYPERLINK("http://evil","x")'] == "s"      # text, not a formula
    assert "+254 712 345678" in cells                          # no apostrophe
