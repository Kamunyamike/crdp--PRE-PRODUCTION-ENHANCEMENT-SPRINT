"""In-process domain event bus — the hook future extensions (AI analysis, risk scoring,
estimation) subscribe to. Handlers never break the publishing flow."""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Callable

from ..logging_config import get_logger

log = get_logger("events")

SUBMISSION_CREATED = "submission.created"
STATUS_CHANGED = "submission.status_changed"
REPORT_GENERATED = "report.generated"

Handler = Callable[[str, dict[str, Any]], None]


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = defaultdict(list)

    def subscribe(self, event: str, handler: Handler) -> None:
        self._handlers[event].append(handler)

    def publish(self, event: str, payload: dict[str, Any]) -> None:
        for handler in list(self._handlers.get(event, [])) + list(self._handlers.get("*", [])):
            try:
                handler(event, payload)
            except Exception:
                log.exception("event handler failed for %s", event)


bus = EventBus()
