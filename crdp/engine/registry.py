"""Question-type registry.

Each question type knows how to tell if an answer is empty, validate it, serialise it to JSON,
and render it as text. The Streamlit renderer for each type lives in `crdp/ui/widgets.py`.

To add a type: subclass `QuestionType`, then `register(MyType())`, and add a renderer.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from .models import Question

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9 ()\-]{7,20}$")
URL_RE = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.IGNORECASE)

FORMATS = {"email": EMAIL_RE, "phone": PHONE_RE, "url": URL_RE}


class QuestionType:
    name: str = ""
    multi: bool = False  # value is a list

    # -- emptiness --------------------------------------------------------------
    def is_empty(self, q: Question, value: Any) -> bool:
        if value is None:
            return True
        if isinstance(value, str):
            return value.strip() == ""
        if isinstance(value, (list, tuple, dict, set)):
            return len(value) == 0
        return False

    # -- validation -------------------------------------------------------------
    def validate(self, q: Question, value: Any) -> list[str]:
        return []

    # -- serialisation ----------------------------------------------------------
    def serialize(self, q: Question, value: Any) -> Any:
        return value

    # -- display ----------------------------------------------------------------
    def format(self, q: Question, value: Any, details: dict | None = None) -> str:
        if self.is_empty(q, value):
            return ""
        return str(value)


# ---------------------------------------------------------------------------- text
class TextType(QuestionType):
    name = "text"
    default_max = 500

    def validate(self, q, value):
        errors: list[str] = []
        v = q.validation
        s = str(value)
        max_len = int(v.get("max_length", self.default_max))
        if len(s) > max_len:
            errors.append(f"Must be at most {max_len} characters.")
        if "min_length" in v and len(s.strip()) < int(v["min_length"]):
            errors.append(f"Must be at least {v['min_length']} characters.")
        fmt = v.get("format")
        if fmt in FORMATS and not FORMATS[fmt].match(s.strip()):
            errors.append(f"Enter a valid {fmt}.")
        if "pattern" in v and not re.fullmatch(v["pattern"], s.strip()):
            errors.append(v.get("pattern_message", "Invalid format."))
        return errors

    def serialize(self, q, value):
        return None if value is None else str(value).strip()


class TextAreaType(TextType):
    name = "textarea"
    default_max = 5000


# ---------------------------------------------------------------------------- numbers
class NumberType(QuestionType):
    name = "number"

    def validate(self, q, value):
        try:
            n = float(value)
        except (TypeError, ValueError):
            return ["Enter a number."]
        v = q.validation
        errors = []
        if "min" in v and n < float(v["min"]):
            errors.append(f"Must be at least {v['min']}.")
        if "max" in v and n > float(v["max"]):
            errors.append(f"Must be at most {v['max']}.")
        if v.get("integer") and not float(n).is_integer():
            errors.append("Must be a whole number.")
        return errors

    def serialize(self, q, value):
        if value is None:
            return None
        n = float(value)
        return int(n) if n.is_integer() else n

    def format(self, q, value, details=None):
        if value is None:
            return ""
        n = self.serialize(q, value)
        text = f"{n:,}" if isinstance(n, int) else f"{n:,.2f}".rstrip("0").rstrip(".")
        return f"{text} {q.unit}".strip()


class CurrencyType(NumberType):
    name = "currency"

    def format(self, q, value, details=None):
        if value is None:
            return ""
        cur = (details or {}).get("currency") or q.currency or ""
        return f"{cur} {float(value):,.2f}".strip()


# ---------------------------------------------------------------------------- choices
class SingleChoiceType(QuestionType):
    """radio / selectbox"""

    def validate(self, q, value):
        if q.options and value not in q.options:
            return ["Select one of the listed options."]
        return []

    def format(self, q, value, details=None):
        if self.is_empty(q, value):
            return ""
        other = (details or {}).get("other")
        if other and value == q.other_option:
            return f"{value}: {other}"
        return str(value)


class RadioType(SingleChoiceType):
    name = "radio"


class SelectboxType(SingleChoiceType):
    name = "selectbox"


class MultiChoiceType(QuestionType):
    """multiselect / checkbox group"""

    multi = True

    def validate(self, q, value):
        if not isinstance(value, (list, tuple)):
            return ["Invalid selection."]
        errors = []
        unknown = [x for x in value if q.options and x not in q.options]
        if unknown:
            errors.append("Contains options that are not available.")
        excl = [x for x in value if x in q.exclusive_options]
        if excl and len(value) > 1:
            errors.append(f"'{excl[0]}' cannot be combined with other options.")
        v = q.validation
        if "min_selections" in v and len(value) < int(v["min_selections"]):
            errors.append(f"Select at least {v['min_selections']}.")
        if "max_selections" in v and len(value) > int(v["max_selections"]):
            errors.append(f"Select at most {v['max_selections']}.")
        return errors

    def serialize(self, q, value):
        return list(value) if value is not None else None

    def format(self, q, value, details=None):
        if self.is_empty(q, value):
            return ""
        other = (details or {}).get("other")
        items = [f"{x}: {other}" if (other and x == q.other_option) else str(x) for x in value]
        return ", ".join(items)


class MultiselectType(MultiChoiceType):
    name = "multiselect"


class CheckboxType(MultiChoiceType):
    """With options → multi-choice checkbox group. Without options → single boolean."""

    name = "checkbox"

    def is_empty(self, q, value):
        if not q.options:
            # a required boolean checkbox means "must be ticked"
            return value is not True
        return super().is_empty(q, value)

    def validate(self, q, value):
        if not q.options:
            return [] if isinstance(value, bool) else ["Invalid value."]
        return super().validate(q, value)

    def serialize(self, q, value):
        if not q.options:
            return bool(value)
        return super().serialize(q, value)

    def format(self, q, value, details=None):
        if not q.options:
            return "Yes" if value else "No"
        return super().format(q, value, details)


class RankingType(MultiChoiceType):
    name = "ranking"

    def validate(self, q, value):
        errors = super().validate(q, value)
        if q.validation.get("rank_all") and len(value) != len(q.options):
            errors.append("Rank every option.")
        return errors

    def format(self, q, value, details=None):
        if self.is_empty(q, value):
            return ""
        return " > ".join(f"{i}. {x}" for i, x in enumerate(value, 1))


class MatrixType(QuestionType):
    """Rows × single-choice columns. Value: {row: column}."""

    name = "matrix"

    def validate(self, q, value):
        if not isinstance(value, dict):
            return ["Invalid matrix answer."]
        bad = [c for c in value.values() if c is not None and c not in q.columns]
        if bad:
            return ["Contains invalid choices."]
        missing = [r for r, c in value.items() if c in (None, "")]
        if q.required and missing:  # audit finding QA-01: a required matrix needs every row
            return [f"Choose an option for every row ({', '.join(map(str, missing[:3]))}"
                    f"{'…' if len(missing) > 3 else ''})."]
        return []

    def is_empty(self, q, value):
        return not value or all(v in (None, "") for v in value.values())

    def serialize(self, q, value):
        return {k: v for k, v in (value or {}).items() if v not in (None, "")}

    def format(self, q, value, details=None):
        if self.is_empty(q, value):
            return ""
        return "; ".join(f"{r}: {c}" for r, c in value.items() if c)


# ---------------------------------------------------------------------------- date/time
class DateType(QuestionType):
    name = "date"

    def validate(self, q, value):
        if not isinstance(value, dt.date):
            try:
                value = dt.date.fromisoformat(str(value))
            except ValueError:
                return ["Enter a valid date."]
        v = q.validation
        today = dt.date.today()
        if v.get("future_only") and value < today:
            return ["Date must be today or later."]
        if v.get("past_only") and value > today:
            return ["Date must be today or earlier."]
        return []

    def serialize(self, q, value):
        if value is None:
            return None
        return value.isoformat() if isinstance(value, dt.date) else str(value)

    def format(self, q, value, details=None):
        return self.serialize(q, value) or ""


class TimeType(QuestionType):
    name = "time"

    def serialize(self, q, value):
        if value is None:
            return None
        return value.strftime("%H:%M") if isinstance(value, dt.time) else str(value)

    def format(self, q, value, details=None):
        return self.serialize(q, value) or ""


# ---------------------------------------------------------------------------- files
class FileUploadType(QuestionType):
    """Value in session: list[{name, size, type, data: bytes}].
    Value after storage: list[{name, size, type, storage_path}]."""

    name = "file_upload"
    multi = True

    def validate(self, q, value):
        if not isinstance(value, list):
            return ["Invalid upload."]
        v = q.validation
        allowed = [e.lower().lstrip(".") for e in v.get("allowed_extensions", [])]
        max_mb = float(v.get("max_size_mb", 10))
        max_files = int(v.get("max_files", 10))
        errors = []
        if len(value) > max_files:
            errors.append(f"Upload at most {max_files} files.")
        for f in value:
            name = str(f.get("name", ""))
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if allowed and ext not in allowed:
                errors.append(f"{name}: file type .{ext or '?'} not allowed ({', '.join(allowed)}).")
            if f.get("size", 0) > max_mb * 1024 * 1024:
                errors.append(f"{name}: larger than {max_mb:g} MB.")
        return errors

    def serialize(self, q, value):
        return [{k: v for k, v in f.items() if k != "data"} for f in (value or [])]

    def format(self, q, value, details=None):
        if self.is_empty(q, value):
            return ""
        return ", ".join(str(f.get("name")) for f in value)


# ---------------------------------------------------------------------------- registry
_REGISTRY: dict[str, QuestionType] = {}


def register(qtype: QuestionType) -> None:
    if not qtype.name:
        raise ValueError("QuestionType must define a name")
    _REGISTRY[qtype.name] = qtype


def get_type(name: str) -> QuestionType:
    try:
        return _REGISTRY[name]
    except KeyError as exc:
        raise KeyError(f"Unknown question type '{name}'") from exc


def type_for(q: Question) -> QuestionType:
    return get_type(q.effective_type)


def registered_types() -> list[str]:
    return sorted(_REGISTRY) + ["conditional_question"]


for _t in (
    TextType(), TextAreaType(), NumberType(), CurrencyType(), RadioType(), SelectboxType(),
    MultiselectType(), CheckboxType(), RankingType(), MatrixType(), DateType(), TimeType(),
    FileUploadType(),
):
    register(_t)
