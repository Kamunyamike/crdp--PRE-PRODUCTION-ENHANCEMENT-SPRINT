"""Pure data models for questionnaires. No I/O, no Streamlit."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class Condition:
    """A node in a condition tree.

    Leaf:      question + operator + value
    Composite: logic in {"all", "any", "not"} with children
    """

    question: Optional[str] = None
    operator: Optional[str] = None
    value: Any = None
    logic: Optional[str] = None
    children: tuple["Condition", ...] = ()

    @property
    def is_leaf(self) -> bool:
        return self.logic is None

    def referenced_questions(self) -> set[str]:
        if self.is_leaf:
            return {self.question} if self.question else set()
        refs: set[str] = set()
        for child in self.children:
            refs |= child.referenced_questions()
        return refs


@dataclass
class Question:
    id: str
    type: str
    label: str
    section_id: str = ""
    help: str = ""
    placeholder: str = ""
    required: bool = False
    options: list[str] = field(default_factory=list)
    allow_other: bool = False
    other_option: str = "Other"
    exclusive_options: list[str] = field(default_factory=list)
    default: Any = None
    depends_on: Optional[Condition] = None
    validation: dict[str, Any] = field(default_factory=dict)
    # matrix
    rows: list[str] = field(default_factory=list)
    rows_from: Optional[str] = None
    columns: list[str] = field(default_factory=list)
    # currency / number display
    currency: Optional[str] = None
    currency_from: Optional[str] = None
    unit: str = ""
    # conditional_question wrapper
    render_as: Optional[str] = None
    # storage mapping for client-info fields → submissions columns
    maps_to: Optional[str] = None
    # free-form hooks for future analyzers / estimators
    tags: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def effective_type(self) -> str:
        """`conditional_question` renders as its `render_as` type."""
        if self.type == "conditional_question":
            return self.render_as or "radio"
        return self.type


@dataclass
class Section:
    id: str
    title: str
    description: str = ""
    questions: list[Question] = field(default_factory=list)
    depends_on: Optional[Condition] = None


@dataclass
class Questionnaire:
    key: str
    version: int
    title: str
    project_type: str = ""
    description: str = ""
    sections: list[Section] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    checksum: str = ""
    source_file: str = ""

    @property
    def version_label(self) -> str:
        return f"v{self.version}"

    @property
    def display_name(self) -> str:
        return f"{self.title} {self.version_label}"

    def questions(self) -> list[Question]:
        return [q for s in self.sections for q in s.questions]

    def question(self, qid: str) -> Question:
        for q in self.questions():
            if q.id == qid:
                return q
        raise KeyError(qid)

    def section(self, sid: str) -> Section:
        for s in self.sections:
            if s.id == sid:
                return s
        raise KeyError(sid)


@dataclass
class ProjectType:
    key: str
    label: str
    questionnaire: str  # file name in questionnaires/
    description: str = ""
    dedicated: bool = True
    icon: str = ""
