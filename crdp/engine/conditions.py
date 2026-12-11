"""Conditional-logic engine.

Parses `depends_on` blocks into `Condition` trees and evaluates them against answers.

Supported forms:
    {question, operator, value}
    {all: [...]}, {any: [...]}, {not: {...}}
    {operator: multiple_conditions, logic: all|any, conditions: [...]}
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from .models import Condition


class ConditionError(ValueError):
    pass


def _norm(v: Any) -> Any:
    if isinstance(v, str):
        return v.strip().casefold()
    if isinstance(v, bool):
        return v
    return v


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _is_answered(actual: Any) -> bool:
    if actual is None:
        return False
    if isinstance(actual, str):
        return actual.strip() != ""
    if isinstance(actual, (list, tuple, dict, set)):
        return len(actual) > 0
    return True


def _equals(actual: Any, expected: Any) -> bool:
    if isinstance(actual, (list, tuple, set)):
        # a multi-select "equals" X when it is exactly [X]
        return len(actual) == 1 and _norm(next(iter(actual))) == _norm(expected)
    if _num(actual) is not None and _num(expected) is not None and not isinstance(actual, str):
        return _num(actual) == _num(expected)
    return _norm(actual) == _norm(expected)


def _contains(actual: Any, expected: Any) -> bool:
    if actual is None:
        return False
    if isinstance(actual, dict):
        actual = list(actual.values())
    if isinstance(actual, (list, tuple, set)):
        return any(_norm(x) == _norm(expected) for x in actual)
    return str(expected).casefold() in str(actual).casefold()


def _in(actual: Any, expected: Any) -> bool:
    options = expected if isinstance(expected, (list, tuple, set)) else [expected]
    if isinstance(actual, (list, tuple, set)):
        return any(_contains(options, a) for a in actual)
    return any(_norm(actual) == _norm(o) for o in options)


def _gt(a, e):
    a, e = _num(a), _num(e)
    return a is not None and e is not None and a > e


def _lt(a, e):
    a, e = _num(a), _num(e)
    return a is not None and e is not None and a < e


OPERATORS: dict[str, Callable[[Any, Any], bool]] = {
    "equals": _equals,
    "not_equals": lambda a, e: _is_answered(a) and not _equals(a, e),
    "contains": _contains,
    "not_contains": lambda a, e: not _contains(a, e),
    "greater_than": _gt,
    "less_than": _lt,
    "greater_or_equal": lambda a, e: _gt(a, e) or (_num(a) is not None and _num(a) == _num(e)),
    "less_or_equal": lambda a, e: _lt(a, e) or (_num(a) is not None and _num(a) == _num(e)),
    "in": _in,
    "not_in": lambda a, e: _is_answered(a) and not _in(a, e),
    "is_answered": lambda a, e: _is_answered(a),
    "is_not_answered": lambda a, e: not _is_answered(a),
}

COMPOSITE = {"all", "any", "not"}


def register_operator(name: str, fn: Callable[[Any, Any], bool]) -> None:
    OPERATORS[name] = fn


# ---------------------------------------------------------------------------- parsing
def parse_condition(spec: Any, where: str = "") -> Condition:
    if not isinstance(spec, Mapping):
        raise ConditionError(f"{where}: depends_on must be a mapping, got {type(spec).__name__}")

    if "all" in spec or "any" in spec:
        logic = "all" if "all" in spec else "any"
        items = spec[logic]
        if not isinstance(items, list) or not items:
            raise ConditionError(f"{where}: '{logic}' needs a non-empty list")
        return Condition(logic=logic, children=tuple(parse_condition(i, where) for i in items))

    if "not" in spec:
        return Condition(logic="not", children=(parse_condition(spec["not"], where),))

    op = spec.get("operator", "equals")
    if op == "multiple_conditions":
        logic = str(spec.get("logic", "all")).lower()
        if logic not in ("all", "any"):
            raise ConditionError(f"{where}: logic must be 'all' or 'any'")
        items = spec.get("conditions") or []
        if not items:
            raise ConditionError(f"{where}: multiple_conditions needs 'conditions'")
        return Condition(logic=logic, children=tuple(parse_condition(i, where) for i in items))

    if op not in OPERATORS:
        raise ConditionError(f"{where}: unknown operator '{op}'. Known: {sorted(OPERATORS)}")
    question = spec.get("question")
    if not question:
        raise ConditionError(f"{where}: condition needs 'question'")
    if op not in ("is_answered", "is_not_answered") and "value" not in spec:
        raise ConditionError(f"{where}: operator '{op}' needs 'value'")
    return Condition(question=str(question), operator=op, value=spec.get("value"))


# ---------------------------------------------------------------------------- evaluation
def evaluate(cond: Condition | None, answers: Mapping[str, Any]) -> bool:
    if cond is None:
        return True
    if cond.logic == "all":
        return all(evaluate(c, answers) for c in cond.children)
    if cond.logic == "any":
        return any(evaluate(c, answers) for c in cond.children)
    if cond.logic == "not":
        return not evaluate(cond.children[0], answers)
    fn = OPERATORS[cond.operator or "equals"]
    try:
        return bool(fn(answers.get(cond.question), cond.value))
    except Exception:  # never let a bad answer crash rendering
        return False


def describe(cond: Condition | None) -> str:
    """Human-readable condition (used in admin/review tooltips and docs)."""
    if cond is None:
        return ""
    if cond.logic in ("all", "any"):
        joiner = " AND " if cond.logic == "all" else " OR "
        return "(" + joiner.join(describe(c) for c in cond.children) + ")"
    if cond.logic == "not":
        return f"NOT {describe(cond.children[0])}"
    return f"{cond.question} {cond.operator} {cond.value!r}"
