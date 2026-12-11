"""Every questionnaire file in the repo must load, be referenced correctly, and be version-locked."""
import pytest

from crdp.config import QUESTIONNAIRE_DIR
from crdp.engine import QuestionnaireRepository, load_catalog, load_questionnaire
from crdp.engine.versioning import check_lock, load_lock

FILES = QuestionnaireRepository(QUESTIONNAIRE_DIR).all_files()


@pytest.mark.parametrize("path", FILES, ids=[p.name for p in FILES])
def test_questionnaire_loads(path):
    qn = load_questionnaire(path)
    assert qn.sections and qn.questions()
    assert path.stem.endswith(f"_v{qn.version}"), "file name should end with _v<version>"


def test_catalog_valid():
    types, data = load_catalog(QUESTIONNAIRE_DIR)
    keys = [t.key for t in types]
    assert len(keys) == len(set(keys))
    assert {"inventory_pos", "school_platform", "ai_application", "healthcare", "ecommerce", "mobile_app",
            "data_analytics", "custom_software"} <= set(keys)
    assert (QUESTIONNAIRE_DIR / data["client_information"]).exists()


def test_versions_locked():
    problems = check_lock(QUESTIONNAIRE_DIR, load_lock(QUESTIONNAIRE_DIR))
    assert not problems, "Questionnaire changed without a version bump, or new version not locked: " \
                         f"{problems}. Run: python scripts/lock_questionnaires.py"


def test_inventory_covers_spec_sections(inventory):
    titles = [s.title for s in inventory.sections]
    for letter in "ABCDEFGHIJKLM":
        assert any(t.startswith(f"{letter}.") for t in titles), letter


def test_all_question_types_used_somewhere():
    used = set()
    for p in FILES:
        for q in load_questionnaire(p).questions():
            used.add(q.type)
    expected = {"text", "textarea", "number", "currency", "radio", "selectbox", "checkbox", "multiselect", "date", "time",
                "file_upload", "ranking", "matrix", "conditional_question"}
    assert expected <= used, expected - used
