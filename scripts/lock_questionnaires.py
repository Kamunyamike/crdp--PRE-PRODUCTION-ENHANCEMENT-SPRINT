"""Record checksums of released questionnaire versions in questionnaires/versions.lock.json.

Usage:
    python scripts/lock_questionnaires.py          # lock new versions, refuse changed ones
    python scripts/lock_questionnaires.py --force  # re-lock (only before any real submissions!)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crdp.config import QUESTIONNAIRE_DIR  # noqa: E402
from crdp.engine.versioning import update_lock  # noqa: E402

if __name__ == "__main__":
    _, msgs = update_lock(QUESTIONNAIRE_DIR, force="--force" in sys.argv)
    for m in msgs or ["nothing to do"]:
        print(m)
    sys.exit(1 if any(m.startswith("REFUSED") for m in msgs) else 0)
