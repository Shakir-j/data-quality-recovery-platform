from decimal import Decimal
import pytest
from pydantic import ValidationError

from app.validation import Column, Schema, Validator, infer, interpret, suggest


@pytest.mark.parametrize("name,values,kind", [
    ("id", ["12", "34"], "string"), ("sku", ["001", "002"], "string"),
    ("other", ["012", "34"], "string"), ("n", ["3", "4"], "integer"),
    ("n", ["3", "4.00"], "decimal"), ("n", ["3", "text"], "string"),
    ("n", [], "string"), ("n", ["1", "0"], "string"),
    ("n", ["false", "TRUE"], "boolean"), ("n", ["Y", "n"], "string"),
    ("n", ["01/02/2024", "02/03/2024"], "string"),
    ("day", ["2024-02-29", "2024-03-01"], "date"),
    ("day", ["2024-02-29T01:00:00"] * 2, "datetime"),
])
def test_guess(name, values, kind):
    result = suggest(name, values)
    assert result["kind"] == kind
    if kind == "string" and values != ["Y", "n"]:
        assert result["reason"]


def test_advisory_bound():
    info = infer(b'n,t\n' + b'2,"a\nb"\n' * 199 + b',\nwrong,x\n')
    assert info["sample_size"] == 200 and info["suggestions"][0]["kind"] == "integer"


def test_strict_types():
    assert interpret("0", "integer") == 0
    assert interpret("False", "boolean", "true/false") is False
    assert interpret("0", "boolean", "1/0") is False
    assert interpret("YES", "boolean", "yes/no") is True
    assert interpret("01/02/2024", "date", "DD/MM/YYYY").month == 2
    assert interpret("01/02/2024", "date", "MM/DD/YYYY").month == 1
    assert interpret("1.2300", "decimal").as_tuple().exponent == -4
    for args in [("1.0", "integer"), ("1e3", "decimal"), ("NaN", "decimal"),
                 ("2024-01-01T12:30:00Z", "datetime", "YYYY-MM-DDTHH:mm:ss"),
                 ("29/02/2023", "date", "DD/MM/YYYY"), ("0", "boolean", "true/false")]:
        with pytest.raises(ValueError):
            interpret(*args)


def test_rules_and_missing():
    v = Validator(Schema(columns=[
        Column(name="amount", kind="decimal", precision=4, scale=2, minimum="0", maximum="1.005",
               exclude_min=True, trim=True, markers=["NA"]),
        Column(name="code", kind="string", required=True, trim=True, min_length=2, max_length=3,
               format="alphanumeric", allowed=["ab"], case_sensitive=False),
        Column(name="active", kind="boolean", format="true/false", required=True),
    ]))
    assert v.evaluate([" NA ", " Ab ", "false"]) == ([], [0])
    assert v.evaluate(["", " ", "0"]) == (["c1.REQUIRED", "c2.INVALID_BOOLEAN"], [0, 1])
    assert v.evaluate(["0", "?", "true"])[0] == [
        "c0.MINIMUM", "c1.TOO_SHORT", "c1.NOT_ALLOWED", "c1.FORMAT"]
    assert v.evaluate(["1.005", "AB", "true"])[0] == ["c0.SCALE"]
    assert v.evaluate(["1.0051", "AB", "true"])[0] == ["c0.MAXIMUM", "c0.PRECISION", "c0.SCALE"]
    assert v.evaluate(["0.20", "abc1", "false"])[0] == ["c1.TOO_LONG", "c1.NOT_ALLOWED"]
    assert v.evaluate(["x"]) == (["row.WIDTH"], [])


@pytest.mark.parametrize("op", ["lt", "le", "gt", "ge", "eq", "sum"])
def test_comparisons(op):
    config = Schema(columns=[Column(name=x, kind="decimal") for x in "abc"],
                    comparisons=[dict(op=op, columns=[0, 1, 2] if op == "sum" else [0, 1])])
    v = Validator(config)
    errors, _ = v.evaluate(["0.3", "0.1", "0.2"])
    assert bool(errors) == (op in ("lt", "le", "eq"))
    assert v.evaluate(["", "0.1", "0.2"])[0] == []
    assert v.evaluate(["bad", "0.1", "0.2"])[0] == ["c0.INVALID_DECIMAL"]
    if op == "sum":
        assert v.evaluate(["100000000000000000000000000000.3",
                           "100000000000000000000000000000.1", "0.2"])[0] == []


@pytest.mark.parametrize("options", [
    dict(kind="decimal", precision=1, scale=2), dict(kind="date"),
    dict(kind="integer", minimum="1", maximum="2", exclude_min=True, exclude_max=True),
    dict(kind="string", markers=["n"], allowed=["n"]), dict(kind="integer", allowed=["n"]),
    dict(kind="string", min_length=4, max_length=3), dict(kind="string", regex=".*"),
    dict(kind="decimal", scale=1, minimum="1.21", maximum="1.29"),
    dict(kind="decimal", precision=2, minimum="100"),
    dict(kind="decimal", precision=2, scale=2, minimum="1.01", maximum="1.09"),
    dict(kind="integer", maximum="-" + "9" * 38, exclude_max=True),
    dict(kind="date", format="YYYY-MM-DD", minimum="9999-12-31", exclude_min=True),
    dict(kind="datetime", format="YYYY-MM-DDTHH:mm:ss", maximum="0001-01-01T00:00:00", exclude_max=True),
])
def test_bad_columns(options):
    with pytest.raises(ValidationError):
        Column(name="x", **options)


def test_ranges_and_comparison_graph():
    columns = [Column(name=name, kind="decimal", precision=2, scale=2,
                      minimum="1.01", maximum="1.10") for name in "abc"]
    rules = [dict(op="le", columns=[0, 1]), dict(op="eq", columns=[1, 2])]
    with pytest.raises(ValidationError, match="Conflicting"):
        Schema(columns=columns, comparisons=rules + [dict(op="gt", columns=[0, 2])])
    with pytest.raises(ValidationError, match="duplicate"):
        Schema(columns=columns, comparisons=rules + [dict(op="ge", columns=[1, 0])])
    schema = Schema(columns=columns, comparisons=rules + [dict(op="ge", columns=[0, 2])])
    assert Validator(schema).evaluate(["1.1"] * 3) == ([], [])


def test_dense_row_retains_every_finding():
    columns = [Column(name=str(i), kind="decimal", maximum="1", precision=2, scale=1)
               for i in range(64)]
    errors, _ = Validator(Schema(columns=columns)).evaluate(["12.34"] * 64)
    assert errors == [f"c{i}.{code}" for i in range(64) for code in ("MAXIMUM", "PRECISION", "SCALE")]
