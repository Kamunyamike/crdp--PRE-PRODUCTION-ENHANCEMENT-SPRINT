"""Questionnaire version immutability.

`questionnaires/versions.lock.json` records the checksum of every (key, version) that has been
released. If a file's content changes while its version stays the same, `check_lock` reports it —
the test suite and the admin System tab both surface this.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .loader import QuestionnaireError, load_questionnaire

LOCK_FILE = "versions.lock.json"


def load_lock(directory: str | Path) -> dict[str, Any]:
    path = Path(directory) / LOCK_FILE
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _files(directory: Path) -> list[Path]:
    return sorted(p for p in directory.iterdir()
                  if p.suffix.lower() in (".yaml", ".yml", ".json")
                  and p.name not in ("catalog.yaml", LOCK_FILE) and not p.name.startswith("_"))


def check_lock(directory: str | Path, lock: dict[str, Any]) -> list[dict[str, str]]:
    problems = []
    for path in _files(Path(directory)):
        try:
            qn = load_questionnaire(path)
        except QuestionnaireError as exc:
            problems.append({"file": path.name, "problem": f"invalid: {exc}"})
            continue
        entry = lock.get(f"{qn.key}@{qn.version}")
        if entry is None:
            problems.append({"file": path.name, "problem": "not locked (new version — run lock script)"})
        elif entry["checksum"] != qn.checksum:
            problems.append({"file": path.name,
                             "problem": f"content changed but version is still {qn.version} — bump the version"})
    return problems


def update_lock(directory: str | Path, force: bool = False) -> tuple[dict[str, Any], list[str]]:
    """Add new versions to the lock. Refuses to overwrite a changed version unless force=True."""
    directory = Path(directory)
    lock = load_lock(directory)
    messages = []
    for path in _files(directory):
        qn = load_questionnaire(path)
        k = f"{qn.key}@{qn.version}"
        entry = {"file": path.name, "checksum": qn.checksum}
        if k not in lock:
            lock[k] = entry
            messages.append(f"locked {k}")
        elif lock[k]["checksum"] != qn.checksum:
            if force:
                lock[k] = entry
                messages.append(f"FORCED re-lock of {k}")
            else:
                messages.append(f"REFUSED {k}: content changed — bump `version` in {path.name}")
    (directory / LOCK_FILE).write_text(json.dumps(dict(sorted(lock.items())), indent=2) + "\n", encoding="utf-8")
    return lock, messages
