import json

import pytest

from app.recommendations import one_edit, suggest, vocabulary
from app.validation import Schema, Validator
from test_schema_api import SAMPLES, parsed

RULES = json.loads((SAMPLES/"repair-rules.json").read_text())["config"]
DATA = (SAMPLES/"repair-orders.csv").read_bytes()


def test_demo_evidence():
    check = Validator(Schema.model_validate(RULES))
    _, *rows = parsed(DATA)
    results = [suggest(check, r) for r in rows[1:]]
    assert [r.get("method") for r in results[:12]] == [
        "spelling", "spelling", "category", "category", "spacing", "date", "equality",
        None, None, None, "spelling", "date"]
    assert all(r["method"] == "category" and r["value"] == "Chennai" for r in results[12:])
    assert results[1]["value"] == "Bangalore" and results[1]["similarity"] == pytest.approx(8/9)
    assert results[4]["value"] == "19.9000" and results[6]["value"] == "North"
    assert "Ambiguous" in results[7]["reason"]
    assert all(not r["remaining"] for r in results if "method" in r)


def test_bounded_matching():
    assert one_edit("abcd", "acbd") and one_edit("a", "ab") and not one_edit("abc", "xyz")
    assert vocabulary("São   Paulo", ["SÃO PAULO"])[0] == "SÃO PAULO"
    for choices in (["Austin","Auston"], ["Auston","Austin"]):
        assert vocabulary("Austan", choices)[0] is None
    assert vocabulary("Pa", ["Par"])[0] is None
    assert vocabulary("Paris", ["PARIS", "paris"])[0] is None


@pytest.mark.parametrize("field,text", [(1, "NY"), (2, "-20"), (2, "1,200.00"), (2, ""),
                                         (3, "04/05/2026"), (3, "2026/02/30"), (5, "unknown")])
def test_abstention(field, text):
    _, row, *_ = parsed(DATA)
    row[field] = text
    assert "reason" in suggest(Validator(Schema.model_validate(RULES)), row)


def test_protected_identifiers_and_context():
    for name in ("account_id", "code", "postalCode", "orderID"):
        check = Validator(Schema.model_validate(dict(columns=[dict(name=name, kind="string", allowed=["Chennai"])])))
        assert "reason" in suggest(check, ["Chennaii"])
    v = Validator(Schema.model_validate(RULES))
    _, row, *_ = parsed(DATA)
    row[4:] = ["", ""]
    assert "reason" in suggest(v, row)
    row[4:] = ["north", "South"]
    assert "reason" in suggest(v, row)


def test_numeric_representation():
    v = Validator(Schema.model_validate(dict(columns=[dict(name="units", kind="integer")])))
    assert suggest(v, ["-100.000"])["value"] == "-100"
    assert "reason" in suggest(v, ["010.00"])
    assert "reason" in suggest(v, ["10.90"])


def test_spaced_integral_decimal_respects_precision_and_constraints():
    v = Validator(Schema.model_validate(dict(columns=[dict(name="units", kind="integer", minimum="-100")])))
    result = suggest(v, [" -100.000 "])
    assert (result["method"], result["value"], result["remaining"]) == ("integer", "-100", [])
    for raw in (" 010.00 ", " -100.001 ", " -101.00 "):
        assert "reason" in suggest(v, [raw])
    decimal = Validator(Schema.model_validate(dict(columns=[dict(name="amount", kind="decimal")])))
    assert suggest(decimal, [" -100.000 "])["value"] == "-100.000"
