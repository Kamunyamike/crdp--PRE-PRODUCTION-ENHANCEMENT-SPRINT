"""Extension registry. Empty in Version 1.

Future usage:
    from crdp.extensions import registry
    registry.register(MyRiskScorer())
Extensions whose `triggers` list a domain event are subscribed to the event bus at startup.
"""
from __future__ import annotations

from typing import Any

from ..logging_config import get_logger
from .base import Extension

log = get_logger("extensions")
_EXTENSIONS: dict[str, Extension] = {}


def register(ext: Extension) -> None:
    if not ext.name:
        raise ValueError("Extension needs a name")
    _EXTENSIONS[ext.name] = ext


def get(name: str) -> Extension | None:
    return _EXTENSIONS.get(name)


def all_extensions() -> list[Extension]:
    return list(_EXTENSIONS.values())


def attach(bus, repo) -> None:
    """Subscribe triggered extensions to the bus. Execution is deliberately not implemented in V1:
    the handler only logs, so registering an extension early can't change V1 behaviour."""
    for ext in _EXTENSIONS.values():
        for event in ext.triggers:
            def _handler(evt: str, payload: dict[str, Any], _ext=ext) -> None:
                log.info("extension %s would run on %s (not enabled in V1)", _ext.name, evt)
            bus.subscribe(event, _handler)
