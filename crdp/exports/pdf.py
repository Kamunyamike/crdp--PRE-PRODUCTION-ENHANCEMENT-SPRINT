"""PDF requirements report (ReportLab Platypus)."""
from __future__ import annotations

import io
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..engine.answers import records_by_section
from .flatten import client_pairs, format_ts, summary_pairs

NAVY = colors.HexColor("#1F3A5F")
LIGHT = colors.HexColor("#EEF2F7")
GRID = colors.HexColor("#D0D7E2")


def _styles():
    ss = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=ss["Title"], textColor=NAVY, fontSize=18, alignment=TA_LEFT,
                                spaceAfter=2 * mm),
        "subtitle": ParagraphStyle("st", parent=ss["Normal"], textColor=colors.HexColor("#4B5563"),
                                   fontSize=9.5, spaceAfter=5 * mm),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], textColor=NAVY, fontSize=12.5,
                             spaceBefore=5 * mm, spaceAfter=2 * mm),
        "cell": ParagraphStyle("c", parent=ss["Normal"], fontSize=9, leading=11.5),
        "cellb": ParagraphStyle("cb", parent=ss["Normal"], fontSize=9, leading=11.5,
                                fontName="Helvetica-Bold", textColor=colors.HexColor("#111827")),
        "small": ParagraphStyle("s", parent=ss["Normal"], fontSize=8, textColor=colors.HexColor("#6B7280")),
    }


def _p(text: Any, style) -> Paragraph:
    return Paragraph(escape(str(text if text is not None else "")).replace("\n", "<br/>"), style)


def _kv_table(pairs: list[tuple[str, str]], st, widths=(55 * mm, 115 * mm)) -> Table:
    data = [[_p(k, st["cellb"]), _p(v, st["cell"])] for k, v in pairs]
    t = Table(data, colWidths=widths, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, GRID),
        ("BACKGROUND", (0, 0), (0, -1), LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def submission_pdf(sub: dict[str, Any], answers: list[dict[str, Any]], org_name: str = "",
                   org_contact: str = "") -> bytes:
    buf = io.BytesIO()
    st = _styles()
    ref = sub.get("reference_code", "")

    def _decorate(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#6B7280"))
        canvas.drawString(18 * mm, 10 * mm, f"{org_name} · {ref} · Confidential")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.setStrokeColor(NAVY)
        canvas.setLineWidth(2)
        canvas.line(18 * mm, A4[1] - 12 * mm, A4[0] - 18 * mm, A4[1] - 12 * mm)
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm,
                            title=f"Requirements — {sub.get('business_name', '')}",
                            author=org_name or "CRDP")
    story: list = [
        _p("Software Requirements Discovery Report", st["title"]),
        _p(f"{sub.get('business_name', '')} · {sub.get('project_type_label') or sub.get('project_type')}"
           f" · submitted {format_ts(sub.get('submitted_at'))}", st["subtitle"]),
        _p("Submission", st["h2"]),
        _kv_table(summary_pairs(sub), st),
    ]
    cp = client_pairs(sub)
    if cp:
        story += [_p("Client Information", st["h2"]), _kv_table(cp, st)]

    for section, recs in records_by_section(answers):
        data = [[_p("Question", st["cellb"]), _p("Answer", st["cellb"])]]
        data += [[_p(r.get("question_label"), st["cell"]), _p(r.get("answer_text"), st["cell"])] for r in recs]
        t = Table(data, colWidths=(70 * mm, 100 * mm), repeatRows=1, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
            ("GRID", (0, 0), (-1, -1), 0.4, GRID),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAFBFD")]),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        story += [KeepTogether([_p(section, st["h2"]), t]) if len(recs) <= 6 else _p(section, st["h2"])]
        if len(recs) > 6:
            story.append(t)

    story += [Spacer(1, 8 * mm),
              _p(f"Prepared by {org_name}. {org_contact}".strip(), st["small"]),
              _p("This report reflects the client's answers as submitted. Items will be confirmed "
                 "during requirements review before estimation.", st["small"])]
    doc.build(story, onFirstPage=_decorate, onLaterPages=_decorate)
    return buf.getvalue()
