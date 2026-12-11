"""Export generators. All work from stored submission + answer dicts."""
from .flatten import EXPORT_COLUMNS, many_submission_rows, submission_rows
from .pdf import submission_pdf
from .tabular import all_csv, all_excel, submission_csv, submission_excel

CONTENT_TYPES = {
    "pdf": "application/pdf",
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

__all__ = [
    "EXPORT_COLUMNS", "CONTENT_TYPES", "submission_rows", "many_submission_rows",
    "submission_pdf", "submission_csv", "submission_excel", "all_csv", "all_excel",
]
