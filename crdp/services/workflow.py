"""Submission status workflow, driven by config/workflow.yaml."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..engine.loader import read_definition_file
from ..logging_config import get_logger
from .events import STATUS_CHANGED, EventBus
from .repository import Repository

log = get_logger("workflow")


class WorkflowError(ValueError):
    pass


@dataclass
class Status:
    name: str
    color: str
    transitions: list[str]


class Workflow:
    def __init__(self, path: str | Path):
        data = read_definition_file(path)
        self.initial: str = data.get("initial_status", "New")
        self.statuses: dict[str, Status] = {}
        for s in data.get("statuses", []):
            self.statuses[s["name"]] = Status(s["name"], s.get("color", "#6b7280"), list(s.get("transitions", [])))
        self.awaiting_action: list[str] = list(data.get("awaiting_action", []))
        for s in self.statuses.values():
            for t in s.transitions:
                if t not in self.statuses:
                    raise WorkflowError(f"workflow.yaml: '{s.name}' → unknown status '{t}'")
        if self.initial not in self.statuses:
            raise WorkflowError("workflow.yaml: initial_status is not a defined status")

    @property
    def names(self) -> list[str]:
        return list(self.statuses)

    def allowed(self, current: str) -> list[str]:
        st = self.statuses.get(current)
        return list(st.transitions) if st else list(self.statuses)

    def color(self, status: str) -> str:
        return self.statuses.get(status, Status(status, "#6b7280", [])).color


class WorkflowService:
    def __init__(self, workflow: Workflow, repo: Repository, bus: EventBus):
        self.workflow, self.repo, self.bus = workflow, repo, bus

    def change_status(self, submission: dict[str, Any], to: str, note: str, actor: str) -> dict[str, Any]:
        current = submission["status"]
        if to == current:
            raise WorkflowError("Submission already has this status.")
        if to not in self.workflow.allowed(current):
            raise WorkflowError(f"Cannot move from '{current}' to '{to}'.")
        note = (note or "").strip()[:2000]
        updated = self.repo.change_status(submission["id"], current, to, note, actor)
        self.repo.log_audit("submission.status_changed", "submission", submission["id"], actor,
                            {"from": current, "to": to, "note": note})
        log.info("status %s: %s → %s by %s", submission.get("reference_code"), current, to, actor)
        self.bus.publish(STATUS_CHANGED, {"submission": updated, "from": current, "to": to, "actor": actor})
        return updated
