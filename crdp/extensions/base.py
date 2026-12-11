"""Extension interfaces for future CRDP capabilities.

NOT IMPLEMENTED IN VERSION 1 — these define the seams so the features can be added later
without refactoring the core. Each extension receives stored submissions (with answer snapshots)
and returns a result that can be persisted as a `generated_reports` row with its own
`report_type` (e.g. "analysis", "proposal", "estimate").
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any


@dataclass
class SubmissionBundle:
    """Everything an extension needs about one submission."""

    submission: dict[str, Any]
    answers: list[dict[str, Any]]
    definition: dict[str, Any] | None = None  # questionnaire snapshot (with tags/meta)
    files: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ExtensionResult:
    report_type: str
    title: str
    content: dict[str, Any]          # structured output (stored as generated_reports.metadata)
    document: bytes | None = None    # optional rendered file
    file_name: str | None = None


class Extension(abc.ABC):
    name: str = ""
    version: str = "0.0.0"
    #: domain events that trigger this extension automatically (see services/events.py)
    triggers: tuple[str, ...] = ()

    def handles(self, bundle: SubmissionBundle) -> bool:
        return True


class RequirementsAnalyzer(Extension):
    """Future: AI analysis — gaps, contradictions, clarification questions."""

    triggers = ("submission.created",)

    @abc.abstractmethod
    def analyze(self, bundle: SubmissionBundle) -> ExtensionResult: ...


class RiskScorer(Extension):
    """Future: score delivery risk from tagged answers (e.g. tags: [complexity:offline])."""

    triggers = ("submission.created",)

    @abc.abstractmethod
    def score(self, bundle: SubmissionBundle) -> ExtensionResult: ...


class CostEstimator(Extension):
    """Future: estimate effort/cost once a submission is Approved For Estimation."""

    @abc.abstractmethod
    def estimate(self, bundle: SubmissionBundle) -> ExtensionResult: ...


class ArchitectureRecommender(Extension):
    """Future: recommend stack/architecture (e.g. offline-first PWA when offline is Critical)."""

    @abc.abstractmethod
    def recommend(self, bundle: SubmissionBundle) -> ExtensionResult: ...


class ProposalGenerator(Extension):
    """Future: produce a client proposal from answers + estimate + architecture."""

    @abc.abstractmethod
    def generate(self, bundle: SubmissionBundle, context: dict[str, Any]) -> ExtensionResult: ...


class QuestionnaireBuilder(abc.ABC):
    """Future: visual builder. Must produce a dict that `engine.parse_questionnaire` accepts;
    saving writes a NEW version (versions are immutable)."""

    @abc.abstractmethod
    def list_definitions(self) -> list[dict[str, Any]]: ...

    @abc.abstractmethod
    def save_definition(self, definition: dict[str, Any], author: str) -> dict[str, Any]: ...
