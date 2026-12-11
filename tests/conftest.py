import datetime as dt
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from crdp.config import QUESTIONNAIRE_DIR, Settings  # noqa: E402
from crdp.container import build_container  # noqa: E402
from crdp.engine import load_questionnaire, visibility_map  # noqa: E402


@pytest.fixture
def settings(tmp_path):
    return Settings(sqlite_path=str(tmp_path / "db.sqlite3"), local_storage_dir=str(tmp_path / "storage"),
                    admin_password="correct horse battery", org_name="Test Consulting",
                    throttle_per_client_per_hour=100, throttle_global_per_hour=1000,
                    throttle_per_email_per_day=100)


@pytest.fixture
def container(settings):
    return build_container(settings)


@pytest.fixture
def inventory():
    return load_questionnaire(QUESTIONNAIRE_DIR / "inventory_pos_v1.yaml")


@pytest.fixture
def inventory_v2():
    return load_questionnaire(QUESTIONNAIRE_DIR / "inventory_pos_v2.yaml")


@pytest.fixture
def client_qn():
    return load_questionnaire(QUESTIONNAIRE_DIR / "client_information_v1.yaml")


@pytest.fixture
def client_answers():
    return {
        "business_name": "Susan Beauty", "contact_person": "Susan W", "email": "Susan@Example.com",
        "phone": "+254 712 345678", "business_location": "Nairobi", "team_size": "1-5",
        "business_structure": "Single Branch", "future_expansion": "May Expand Later",
        "opening_time": dt.time(8), "closing_time": dt.time(20), "primary_currency": "KES", "consent": True,
    }


def autofill(qn, external=None, overrides=None):
    """Answer every visible question with a valid value (iterates until conditionals settle)."""
    ans = dict(overrides or {})
    for _ in range(5):
        _, vis = visibility_map(qn, ans, external)
        changed = False
        for q in qn.questions():
            if not vis[q.id] or q.id in ans:
                continue
            t = q.effective_type
            opts = [o for o in q.options if o not in q.exclusive_options and o != q.other_option]
            if t in ("radio", "selectbox"):
                ans[q.id] = opts[0]
            elif t in ("checkbox",) and not q.options:
                ans[q.id] = True
            elif t in ("checkbox", "multiselect", "ranking"):
                ans[q.id] = opts[:2]
            elif t == "matrix":
                ans[q.id] = {r: q.columns[0] for r in (ans.get(q.rows_from) or q.rows)}
            elif t in ("text", "textarea"):
                ans[q.id] = "A sufficiently long answer for testing."
            elif t in ("number", "currency"):
                ans[q.id] = 5
            elif t == "date":
                ans[q.id] = dt.date.today() + dt.timedelta(days=30)
            elif t == "time":
                ans[q.id] = dt.time(9)
            elif t == "file_upload":
                ans[q.id] = [{"name": "sample.csv", "size": 8, "type": "text/csv", "data": b"a,b\n1,2\n"}]
            changed = True
        if not changed:
            break
    return ans
