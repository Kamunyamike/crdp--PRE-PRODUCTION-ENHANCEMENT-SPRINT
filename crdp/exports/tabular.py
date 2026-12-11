"""CSV and Excel exports."""
from __future__ import annotations

import io
import re
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .flatten import (
    EXPORT_COLUMNS,
    client_pairs,
    format_ts,
    many_submission_rows,
    submission_rows,
    summary_pairs,
)

HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
HEADER_FONT = Font(bold=True, color="FFFFFF")
THIN = Side(style="thin", color="D0D7E2")
BORDER = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


_PLAIN_NUMBER = re.compile(r"[+\-]?[\d\s().,/-]+")


def _safe_cell(v: Any) -> Any:
    """Neutralise CSV formula injection from client-supplied text.

    Values that are only digits/phone punctuation (e.g. "+254 712 345678", "-5") cannot carry a
    formula, so they are left untouched (audit finding EXP-01: phone numbers were exported with a
    visible leading apostrophe)."""
    if isinstance(v, str) and v.startswith(_FORMULA_START) and not _PLAIN_NUMBER.fullmatch(v):
        return "'" + v
    return v


def _df(rows: list[dict[str, Any]], columns: list[str] = EXPORT_COLUMNS) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=columns)
    return df.map(_safe_cell) if hasattr(df, "map") else df.applymap(_safe_cell)


# ---------------------------------------------------------------------------- CSV
def csv_bytes(rows: list[dict[str, Any]]) -> bytes:
    return _df(rows).to_csv(index=False).encode("utf-8-sig")


def submission_csv(sub: dict[str, Any], answers: list[dict[str, Any]]) -> bytes:
    return csv_bytes(submission_rows(sub, answers))


def all_csv(subs: list[dict[str, Any]], answers: list[dict[str, Any]]) -> bytes:
    return csv_bytes(many_submission_rows(subs, answers))


# ---------------------------------------------------------------------------- Excel
def _style_table(ws, n_cols: int, widths: dict[int, int] | None = None) -> None:
    for c in range(1, n_cols + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill, cell.font, cell.border = HEADER_FILL, HEADER_FONT, BORDER
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for row in ws.iter_rows(min_row=2, max_col=n_cols):
        for cell in row:
            cell.alignment, cell.border = WRAP, BORDER
    ws.freeze_panes = "A2"
    if ws.max_row > 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(n_cols)}{ws.max_row}"
    for c in range(1, n_cols + 1):
        letter = get_column_letter(c)
        if widths and c in widths:
            ws.column_dimensions[letter].width = widths[c]
        else:
            longest = max((len(str(x.value or "")) for x in ws[letter][:200]), default=10)
            ws.column_dimensions[letter].width = min(max(12, longest + 2), 60)


def _write_rows(ws, header: list[str], rows: list[list[Any]]) -> None:
    """Excel: every client string is stored as a text cell (data_type 's'), so a value beginning
    with '=' is shown verbatim and never evaluated — no apostrophe needed."""
    ws.append(header)
    for r in rows:
        ws.append([None if (isinstance(v, float) and v != v) else v for v in r])
        for cell in ws[ws.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"


def _sheet_name(name: str, used: set[str]) -> str:
    base = re.sub(r"[\[\]\*\?/\\:]", "", name)[:31] or "Sheet"
    candidate, i = base, 2
    while candidate in used:
        candidate = f"{base[:28]}_{i}"
        i += 1
    used.add(candidate)
    return candidate


def submission_excel(sub: dict[str, Any], answers: list[dict[str, Any]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    _write_rows(ws, ["Field", "Value"], [list(p) for p in summary_pairs(sub)] + [["", ""]]
                + [["Client Information", ""]] + [list(p) for p in client_pairs(sub)])
    _style_table(ws, 2, {1: 34, 2: 70})
    sep_row = len(summary_pairs(sub)) + 3
    ws.cell(row=sep_row, column=1).font = Font(bold=True, color="1F3A5F")

    ws2 = wb.create_sheet("Responses")
    rows = submission_rows(sub, answers)
    _write_rows(ws2, EXPORT_COLUMNS, [[r[c] for c in EXPORT_COLUMNS] for r in rows])
    _style_table(ws2, len(EXPORT_COLUMNS), {1: 14, 9: 48, 10: 60})
    ws2.column_dimensions["A"].hidden = True  # UUID rarely needed by readers; kept for joins

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


SUBMISSION_LIST_COLUMNS = [
    ("Reference", "reference_code"), ("Business Name", "business_name"),
    ("Contact Person", "contact_person"), ("Email", "contact_email"), ("Phone", "contact_phone"),
    ("Project Type", "project_type_label"), ("Questionnaire", "questionnaire_key"),
    ("Questionnaire Version", "questionnaire_version"), ("Status", "status"),
    ("Submission Date", "submitted_at"), ("Submission ID", "id"),
]


def all_excel(subs: list[dict[str, Any]], answers: list[dict[str, Any]]) -> bytes:
    wb = Workbook()
    used: set[str] = set()
    ws = wb.active
    ws.title = _sheet_name("Submissions", used)
    header = [h for h, _ in SUBMISSION_LIST_COLUMNS]
    body = []
    for s in subs:
        row = []
        for _, key in SUBMISSION_LIST_COLUMNS:
            v = s.get(key)
            if key == "submitted_at":
                v = format_ts(v)
            elif key == "questionnaire_version":
                v = f"V{v}"
            row.append(v)
        body.append(row)
    _write_rows(ws, header, body)
    _style_table(ws, len(header))

    rows = many_submission_rows(subs, answers)
    ws2 = wb.create_sheet(_sheet_name("Responses", used))
    _write_rows(ws2, EXPORT_COLUMNS, [[r[c] for c in EXPORT_COLUMNS] for r in rows])
    _style_table(ws2, len(EXPORT_COLUMNS), {1: 14, 9: 48, 10: 60})

    # One wide sheet per questionnaire: one row per submission, one column per question.
    if rows:
        df = pd.DataFrame(rows)
        for key, grp in df.groupby("Questionnaire", sort=True):
            order = list(dict.fromkeys(grp["Question Label"] + " [" + grp["Question ID"] + "]"))
            grp = grp.assign(col=grp["Question Label"] + " [" + grp["Question ID"] + "]")
            wide = grp.pivot_table(index=["Reference", "Business Name", "Questionnaire Version",
                                          "Submission Date"], columns="col", values="Answer",
                                   aggfunc="first").reset_index()
            cols = ["Reference", "Business Name", "Questionnaire Version", "Submission Date"] + \
                [c for c in order if c in wide.columns]
            wide = wide[cols].fillna("")
            wsw = wb.create_sheet(_sheet_name(f"Wide - {key}", used))
            _write_rows(wsw, cols, wide.values.tolist())
            _style_table(wsw, len(cols))
            for c in range(5, len(cols) + 1):
                wsw.column_dimensions[get_column_letter(c)].width = 28

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
