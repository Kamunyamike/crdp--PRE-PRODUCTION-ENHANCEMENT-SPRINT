"""Questionnaire engine: loader, conditions, validation, answer records."""
import datetime as dt

import pytest

from crdp.engine import (
    QuestionnaireError,
    build_answer_records,
    effective_answers,
    evaluate,
    parse_condition,
    parse_questionnaire,
    validate_question,
    validate_questionnaire,
    visibility_map,
)
from crdp.engine.loader import _StrictBoolLoader
import yaml


def qn(questions, sections=None):
    return parse_questionnaire({
        "questionnaire": {"key": "t", "version": 1, "title": "T"},
        "sections": sections or [{"id": "s", "title": "S", "questions": questions}],
    })


# ---------------------------------------------------------------------------- loader
def test_unquoted_yes_no_stay_strings():
    data = yaml.load("options: [Yes, No, On, Off]\nflag: true", Loader=_StrictBoolLoader)
    assert data["options"] == ["Yes", "No", "On", "Off"]
    assert data["flag"] is True


def test_loader_reports_all_errors():
    with pytest.raises(QuestionnaireError) as e:
        qn([
            {"id": "BadId", "type": "text", "label": "x"},
            {"id": "a", "type": "radio", "label": "A"},  # no options
            {"id": "b", "type": "nope", "label": "B"},
            {"id": "c", "type": "text", "label": "C", "depends_on": {"question": "zzz", "value": 1}},
        ])
    msg = str(e.value)
    assert "snake_case" in msg and "needs options" in msg and "unknown type" in msg and "not an earlier" in msg


def test_forward_reference_rejected():
    with pytest.raises(QuestionnaireError, match="not an earlier question"):
        qn([
            {"id": "a", "type": "text", "label": "A", "depends_on": {"question": "b", "operator": "is_answered"}},
            {"id": "b", "type": "text", "label": "B"},
        ])


def test_conditional_question_requires_depends_on_and_render_as():
    with pytest.raises(QuestionnaireError, match="conditional_question requires"):
        qn([{"id": "a", "type": "conditional_question", "label": "A"}])


def test_json_and_yaml_definitions_equivalent(tmp_path):
    import json

    from crdp.engine import load_questionnaire
    raw = {"questionnaire": {"key": "j", "version": 1, "title": "J"},
           "sections": [{"id": "s", "title": "S", "questions": [{"id": "a", "type": "text", "label": "A"}]}]}
    (tmp_path / "j.json").write_text(json.dumps(raw))
    (tmp_path / "j.yaml").write_text(yaml.safe_dump(raw))
    assert load_questionnaire(tmp_path / "j.json").checksum == load_questionnaire(tmp_path / "j.yaml").checksum


# ---------------------------------------------------------------------------- conditions
@pytest.mark.parametrize("spec,answers,expected", [
    ({"question": "a", "operator": "equals", "value": "Yes"}, {"a": "Yes"}, True),
    ({"question": "a", "operator": "equals", "value": "Yes"}, {"a": "yes "}, True),
    ({"question": "a", "operator": "equals", "value": "Yes"}, {}, False),
    ({"question": "a", "operator": "not_equals", "value": "No"}, {"a": "Yes"}, True),
    ({"question": "a", "operator": "not_equals", "value": "No"}, {}, False),  # unanswered stays hidden
    ({"question": "a", "operator": "contains", "value": "M-Pesa"}, {"a": ["Cash", "M-Pesa"]}, True),
    ({"question": "a", "operator": "contains", "value": "M-Pesa"}, {"a": ["Cash"]}, False),
    ({"question": "a", "operator": "not_contains", "value": "None"}, {"a": ["Sales"]}, True),
    ({"question": "a", "operator": "greater_than", "value": 10}, {"a": 11}, True),
    ({"question": "a", "operator": "greater_than", "value": 10}, {"a": "abc"}, False),
    ({"question": "a", "operator": "less_than", "value": 10}, {"a": 3}, True),
    ({"question": "a", "operator": "less_than", "value": 10}, {"a": None}, False),
    ({"question": "a", "operator": "in", "value": ["Important", "Critical"]}, {"a": "Critical"}, True),
    ({"question": "a", "operator": "in", "value": ["Important", "Critical"]}, {"a": "Nice To Have"}, False),
    ({"question": "a", "operator": "is_answered"}, {"a": []}, False),
    ({"all": [{"question": "a", "value": "Yes"}, {"question": "b", "operator": "greater_than", "value": 1}]},
     {"a": "Yes", "b": 2}, True),
    ({"any": [{"question": "a", "value": "Yes"}, {"question": "b", "value": "Yes"}]}, {"b": "Yes"}, True),
    ({"not": {"question": "a", "value": "Yes"}}, {"a": "No"}, True),
    ({"operator": "multiple_conditions", "logic": "any",
      "conditions": [{"question": "a", "value": "X"}, {"question": "b", "operator": "contains", "value": "Y"}]},
     {"b": ["Y"]}, True),
    ({"operator": "multiple_conditions", "logic": "all",
      "conditions": [{"question": "a", "value": "X"}, {"question": "b", "operator": "contains", "value": "Y"}]},
     {"b": ["Y"]}, False),
])
def test_operators(spec, answers, expected):
    assert evaluate(parse_condition(spec), answers) is expected


def test_unknown_operator_rejected():
    with pytest.raises(ValueError, match="unknown operator"):
        parse_condition({"question": "a", "operator": "approximately", "value": 1})


def test_spec_example_customer_credit(inventory):
    _, vis = visibility_map(inventory, {"customer_credit_sales": "Yes"})
    assert vis["track_customer_balances"]
    _, vis = visibility_map(inventory, {"customer_credit_sales": "No"})
    assert not vis["track_customer_balances"]


def test_chained_conditions_collapse(inventory):
    a = {"discount_permissions": "Owner Only", "max_discount": "Custom", "max_discount_custom": 25}
    _, vis = visibility_map(inventory, a)
    assert vis["max_discount"] and vis["max_discount_custom"]
    a["discount_permissions"] = "No Discounts"
    _, vis = visibility_map(inventory, a)
    assert not vis["max_discount"] and not vis["max_discount_custom"]
    assert "max_discount_custom" not in effective_answers(inventory, a)


def test_cross_section_condition(inventory):
    _, vis = visibility_map(inventory, {"payment_methods": ["M-Pesa"]})
    assert vis["mpesa_integration_type"]
    _, vis = visibility_map(inventory, {"payment_methods": ["Cash"], "required_integrations": ["None"]})
    assert not vis["mpesa_integration_type"]


def test_offline_block(inventory):
    for level, shown in [("Important", True), ("Critical", True), ("Nice To Have", False)]:
        _, vis = visibility_map(inventory, {"offline_operations": level})
        assert all(vis[q] is shown for q in ("offline_functions", "auto_sync", "offline_stock_handling",
                                              "offline_receipts"))


# ---------------------------------------------------------------------------- validation
def test_validation_rules(inventory):
    q = inventory.question("notifications")
    assert validate_question(q, ["None", "Low Stock"])  # exclusive option
    assert not validate_question(q, ["None"])
    assert validate_question(inventory.question("vat_rate"), 150)
    assert validate_question(inventory.question("target_launch_date"), dt.date(2000, 1, 1))
    q = inventory.question("payment_methods")
    assert validate_question(q, ["Other"], "") == ["Please specify 'Other'."]
    assert validate_question(q, ["Other"], "Cheque") == []


def test_email_and_phone_formats(client_qn):
    assert validate_question(client_qn.question("email"), "not-an-email")
    assert not validate_question(client_qn.question("email"), "a@b.co")
    assert validate_question(client_qn.question("phone"), "call me")
    assert validate_question(client_qn.question("consent"), False) == ["This question is required."]


def test_hidden_required_questions_not_validated(inventory):
    from tests.conftest import autofill
    ans = autofill(inventory, overrides={"customer_credit_sales": "No"})
    assert "track_customer_balances" not in ans
    assert validate_questionnaire(inventory, ans) == {}


def test_full_questionnaire_requires_answers(inventory):
    errs = validate_questionnaire(inventory, {})
    assert "products_inventory" in errs and "product_types" in errs["products_inventory"]


def test_file_upload_validation(inventory):
    q = inventory.question("sample_data_files")
    assert validate_question(q, [{"name": "x.exe", "size": 10}])
    assert validate_question(q, [{"name": "big.csv", "size": 50 * 1024 * 1024}])
    assert not validate_question(q, [{"name": "ok.csv", "size": 100}])


# ---------------------------------------------------------------------------- records
def test_answer_records_snapshot(inventory):
    from tests.conftest import autofill
    ans = autofill(inventory, overrides={"payment_methods": ["Cash", "Other"], "payment_methods__other": "Cheque"})
    recs = build_answer_records(inventory, ans, {}, {"client.primary_currency": "KES"})
    by_id = {r.question_id: r for r in recs}
    assert by_id["payment_methods"].answer_text == "Cash, Other: Cheque"
    assert by_id["payment_methods"].section_title == "C. Sales & POS"
    assert by_id["average_daily_sales"].answer_text == "KES 5.00"
    assert by_id["module_priorities"].answer_value == {"Dashboard": "Must Have", "Products": "Must Have"}
    assert by_id["target_launch_date"].answer_value == ans["target_launch_date"].isoformat()
    assert [r.position for r in recs] == sorted(r.position for r in recs)
