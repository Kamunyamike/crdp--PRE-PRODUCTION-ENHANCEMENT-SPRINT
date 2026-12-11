"""Load and strictly validate questionnaire definitions from YAML or JSON."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml

from .conditions import ConditionError, parse_condition
from .models import Condition, ProjectType, Question, Questionnaire, Section
from .registry import registered_types

ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
CHOICE_TYPES = {"radio", "selectbox", "multiselect", "checkbox", "ranking"}
EXTERNAL_PREFIX = "client."  # conditions may reference client-information answers


class QuestionnaireError(ValueError):
    """Raised when a definition is malformed. Message lists every problem found."""


# ---------------------------------------------------------------------------- YAML
class _StrictBoolLoader(yaml.SafeLoader):
    """SafeLoader where only true/false are booleans.

    Stock PyYAML (YAML 1.1) turns unquoted Yes/No/On/Off into booleans, which would silently
    turn the option "Yes" into True and break every condition comparing to "Yes".
    """


_StrictBoolLoader.yaml_implicit_resolvers = {
    k: [(tag, rx) for tag, rx in v if tag != "tag:yaml.org,2002:bool"]
    for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_StrictBoolLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool",
    re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
    list("tTfF"),
)


def read_definition_file(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
    elif path.suffix.lower() in (".yaml", ".yml"):
        data = yaml.load(text, Loader=_StrictBoolLoader)  # noqa: S506 - SafeLoader subclass
    else:
        raise QuestionnaireError(f"{path.name}: unsupported format (use .yaml, .yml or .json)")
    if not isinstance(data, dict):
        raise QuestionnaireError(f"{path.name}: top level must be a mapping")
    return data


def checksum(raw: dict[str, Any]) -> str:
    canonical = json.dumps(raw, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------- parsing
def _str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        value = [value]
    return [str(v) for v in value]


def _parse_question(spec: dict, section_id: str, errors: list[str]) -> Question | None:
    qid = str(spec.get("id", ""))
    where = f"question '{qid or '?'}' in section '{section_id}'"
    if not ID_RE.match(qid):
        errors.append(f"{where}: id must be snake_case (a-z, 0-9, _), starting with a letter")
        return None
    qtype = spec.get("type")
    if qtype not in registered_types():
        errors.append(f"{where}: unknown type '{qtype}'. Known: {registered_types()}")
        return None
    label = spec.get("label")
    if not label:
        errors.append(f"{where}: label is required")

    depends_on: Condition | None = None
    if spec.get("depends_on") is not None:
        try:
            depends_on = parse_condition(spec["depends_on"], where)
        except ConditionError as exc:
            errors.append(str(exc))

    q = Question(
        id=qid,
        type=qtype,
        label=str(label or qid),
        section_id=section_id,
        help=str(spec.get("help", "") or ""),
        placeholder=str(spec.get("placeholder", "") or ""),
        required=bool(spec.get("required", False)),
        options=_str_list(spec.get("options")),
        allow_other=bool(spec.get("allow_other", False)),
        other_option=str(spec.get("other_option", "Other")),
        exclusive_options=_str_list(spec.get("exclusive_options")),
        default=spec.get("default"),
        depends_on=depends_on,
        validation=dict(spec.get("validation") or {}),
        rows=_str_list(spec.get("rows")),
        rows_from=spec.get("rows_from"),
        columns=_str_list(spec.get("columns")),
        currency=spec.get("currency"),
        currency_from=spec.get("currency_from"),
        unit=str(spec.get("unit", "") or ""),
        render_as=spec.get("render_as"),
        maps_to=spec.get("maps_to"),
        tags=_str_list(spec.get("tags")),
        meta=dict(spec.get("meta") or {}),
    )

    etype = q.effective_type
    if qtype == "conditional_question":
        if depends_on is None:
            errors.append(f"{where}: conditional_question requires depends_on")
        if q.render_as in (None, "conditional_question") or q.render_as not in registered_types():
            errors.append(f"{where}: conditional_question requires a valid render_as type")
    if etype in CHOICE_TYPES and not (etype == "checkbox" and not q.options):
        if not q.options:
            errors.append(f"{where}: type '{etype}' needs options")
        if len(set(q.options)) != len(q.options):
            errors.append(f"{where}: duplicate options")
    if etype == "matrix":
        if not q.columns:
            errors.append(f"{where}: matrix needs columns")
        if not q.rows and not q.rows_from:
            errors.append(f"{where}: matrix needs rows or rows_from")
    for opt in q.exclusive_options:
        if opt not in q.options:
            errors.append(f"{where}: exclusive option '{opt}' is not in options")
    if q.allow_other and q.other_option not in q.options:
        errors.append(f"{where}: allow_other requires '{q.other_option}' in options")
    return q


def parse_questionnaire(raw: dict[str, Any], source: str = "<dict>") -> Questionnaire:
    errors: list[str] = []
    meta = raw.get("questionnaire") or {}
    key = str(meta.get("key", ""))
    if not ID_RE.match(key):
        errors.append("questionnaire.key must be snake_case")
    version = meta.get("version")
    if not isinstance(version, int) or version < 1:
        errors.append("questionnaire.version must be a positive integer")
    if not meta.get("title"):
        errors.append("questionnaire.title is required")

    sections: list[Section] = []
    seen_q: list[str] = []
    seen_s: set[str] = set()
    for i, s_spec in enumerate(raw.get("sections") or []):
        sid = str(s_spec.get("id", ""))
        if not ID_RE.match(sid):
            errors.append(f"section #{i + 1}: id must be snake_case")
            continue
        if sid in seen_s:
            errors.append(f"section '{sid}': duplicate id")
        seen_s.add(sid)
        s_dep = None
        if s_spec.get("depends_on") is not None:
            try:
                s_dep = parse_condition(s_spec["depends_on"], f"section '{sid}'")
            except ConditionError as exc:
                errors.append(str(exc))
        section = Section(
            id=sid,
            title=str(s_spec.get("title", sid)),
            description=str(s_spec.get("description", "") or ""),
            depends_on=s_dep,
        )
        q_specs = s_spec.get("questions") or []
        if not q_specs:
            errors.append(f"section '{sid}': has no questions")
        if s_dep is not None:
            _check_refs(s_dep, set(seen_q), f"section '{sid}'", errors)
        for q_spec in q_specs:
            q = _parse_question(q_spec or {}, sid, errors)
            if q is None:
                continue
            if q.id in seen_q:
                errors.append(f"question '{q.id}': duplicate id")
            if q.depends_on is not None:
                _check_refs(q.depends_on, set(seen_q), f"question '{q.id}'", errors)
            if q.rows_from and q.rows_from not in seen_q:
                errors.append(f"question '{q.id}': rows_from '{q.rows_from}' must be an earlier question")
            seen_q.append(q.id)
            section.questions.append(q)
        sections.append(section)

    if not sections:
        errors.append("questionnaire has no sections")
    if errors:
        raise QuestionnaireError(f"{source}:\n  - " + "\n  - ".join(errors))

    return Questionnaire(
        key=key,
        version=int(version),
        title=str(meta["title"]),
        project_type=str(meta.get("project_type", key)),
        description=str(meta.get("description", "") or ""),
        sections=sections,
        raw=raw,
        checksum=checksum(raw),
        source_file=source,
    )


def _check_refs(cond: Condition, earlier: set[str], where: str, errors: list[str]) -> None:
    for ref in cond.referenced_questions():
        if ref.startswith(EXTERNAL_PREFIX):
            continue
        if ref not in earlier:
            errors.append(f"{where}: depends on '{ref}', which is not an earlier question")


def load_questionnaire(path: str | Path) -> Questionnaire:
    path = Path(path)
    return parse_questionnaire(read_definition_file(path), source=path.name)


# ---------------------------------------------------------------------------- catalog
def load_catalog(directory: str | Path) -> tuple[list[ProjectType], dict[str, Any]]:
    """Read questionnaires/catalog.yaml → project types + global settings."""
    directory = Path(directory)
    data = read_definition_file(directory / "catalog.yaml")
    fallback = data.get("fallback_questionnaire")
    types: list[ProjectType] = []
    errors: list[str] = []
    for spec in data.get("project_types") or []:
        file = spec.get("questionnaire") or fallback
        if not file:
            errors.append(f"project type '{spec.get('key')}' has no questionnaire and no fallback")
            continue
        if not (directory / file).exists():
            errors.append(f"project type '{spec.get('key')}': file {file} not found")
            continue
        types.append(
            ProjectType(
                key=str(spec["key"]),
                label=str(spec["label"]),
                questionnaire=str(file),
                description=str(spec.get("description", "") or ""),
                dedicated=bool(spec.get("questionnaire")),
                icon=str(spec.get("icon", "") or ""),
            )
        )
    if errors:
        raise QuestionnaireError("catalog.yaml:\n  - " + "\n  - ".join(errors))
    return types, data


class QuestionnaireRepository:
    """File-backed lookup with caching. Also resolves historical versions from DB snapshots."""

    def __init__(self, directory: str | Path):
        self.directory = Path(directory)
        self._cache: dict[str, Questionnaire] = {}

    def get(self, file_name: str) -> Questionnaire:
        path = self.directory / file_name
        mtime = path.stat().st_mtime
        cache_key = f"{file_name}:{mtime}"
        if cache_key not in self._cache:
            self._cache[cache_key] = load_questionnaire(path)
        return self._cache[cache_key]

    def all_files(self) -> list[Path]:
        return sorted(
            p for p in self.directory.iterdir()
            if p.suffix.lower() in (".yaml", ".yml", ".json")
            and p.name not in ("catalog.yaml", "versions.lock.json") and not p.name.startswith("_")
        )

    @staticmethod
    def from_snapshot(definition: dict[str, Any]) -> Questionnaire:
        """Rebuild an old version from the snapshot stored in questionnaire_definitions."""
        return parse_questionnaire(definition, source="snapshot")
