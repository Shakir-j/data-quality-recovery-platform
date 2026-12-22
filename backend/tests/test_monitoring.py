from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from app import drift, worker
from app.validation import Schema
from check_restart import lab
from test_corrections import correct, proposal
from test_imports import factory_for, upload, URL
from test_reconciliation import DEMO, policy
from test_schema_api import SAMPLES, save, start
from test_sessions import SESSION, browser, db, isolated, settings

DATA = "/api/v1/datasets"
RULES = "/api/v1/templates"
ORDER = dict(name="Order rules", format="rules-v1", version=1, config=policy(0))


def create(c, name="Orders"):
    return c.post(DATA, json={"name": name}).raise_for_status().json()["id"]


def send(c, ds, raw=DEMO, key=None, api=False):
    return c.post(URL + ("/json" if api else ""), params=dict(
        dataset_id=ds, filename="orders.json" if api else "orders.csv"), content=raw,
        headers={"Content-Type": "application/json" if api else "text/csv", "Idempotency-Key": str(key or uuid4())})


def finish(c, db, ident, config):
    path = URL+"/"+ident
    token = save(c, path, config).raise_for_status().json()["config_digest"]
    start(c, path, token).raise_for_status()
    assert worker.run_once(factory_for(db))
    assert c.get(path).json()["status"] == "completed"
    return path


def test_ownership_and_retry(settings, db):
    with browser(settings, db) as c, browser(settings, db) as other:
        c.post(SESSION)
        other.post(SESSION)
        ds = create(c)
        assert create(c) == ds
        assert c.get(DATA+"/"+ds).json()["items"] == []
        key = uuid4()
        ident = send(c, ds, key=key).json()["id"]
        for params in ({"name": "orders"}, {"version": 1}, {"name": "bad\0name", "version": 1},
                       {"name": "orders", "version": 2**64}):
            assert c.get(URL+"/"+ident+"/drift", params=params).status_code == 422
        assert send(c, ds, key=key).json()["id"] == ident
        assert send(c, create(c, "Other"), key=key).status_code == 409
        assert send(other, ds).status_code == other.get(DATA+"/"+ds).status_code == 404
        assert other.get(URL+"/"+ident+"/drift").status_code == 404
        assert upload(c).status_code == 201
        assert len(c.get(DATA+"/"+ds).json()["items"]) == 1
        assert other.get(DATA).json() == []
        c.delete(SESSION)
        assert c.get(DATA+"/"+ds).status_code == 401


def test_contract_freeze_and_reorder(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        ds = create(c)
        c.post(RULES, json=ORDER).raise_for_status()
        ident = send(c, ds, b'{"amount":5,"order_id":"01","customer":"A"}', api=True).json()["id"]
        mapped = c.get(URL+"/"+ident+"/drift?name=Order%20rules&version=1").json()
        assert mapped["findings"] == [] and mapped["config"]["business_key"] == [1]
        path = finish(c, db, ident, mapped["config"])
        original = c.get(path+"/schema").json()
        c.post(RULES, json=ORDER | dict(version=2, config=policy())).raise_for_status()
        assert c.post(RULES, json=ORDER | dict(version=2)).status_code == 422
        assert c.get(path+"/schema").json() == original
        assert [r["version"] for r in c.get(RULES).json()] == [2, 1]
        second = finish(c, db, send(c, ds).json()["id"], policy(0))
        url = DATA+"/"+ds
        comparison = c.get(url+"/compare/"+second.split("/")[-1]).json()
        assert "40 rows" in comparison["note"] and not comparison["findings"]
        before = c.get(url).json()["items"][1]
        correct(c, second, proposal(5, 2, "15"))
        after = c.get(url).json()["items"][1]
        assert after["source"] == before["current"] and after["revision"] == 2
        assert after["current"]["invalid"] == 1 and after["source"]["invalid"] == 2
        assert c.get(url+"/compare/"+second.split("/")[-1]).json() == comparison


@pytest.mark.parametrize("bad", [dict(format="v3"), dict(version=4), dict(config=policy(9)),
                                 dict(config=policy() | {"expression": "eval()"}),
                                 dict(config={"columns": [dict(name="x", kind="date")]}),
                                 dict(config=dict(columns=[dict(name="x", kind="string")]*2, business_key=[]))])
def test_invalid_contract(settings, db, bad):
    with browser(settings, db) as c:
        c.post(SESSION)
        assert c.post(RULES, json=ORDER | bad).status_code == 422
        assert c.get(RULES).json() == []


def test_orders_template_and_manual_key_have_same_effective_contract(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        ds = create(c)
        url = DATA+"/"+ds
        c.post(RULES+"/import", content=(SAMPLES/"monitor-rules.json").read_bytes(),
               headers={"Content-Type": "application/json"}).raise_for_status()
        first = send(c, ds, (SAMPLES/"monitor-2-healthy.csv").read_bytes()).json()["id"]
        template = c.get(URL+"/"+first+"/drift?name=Orders&version=1").json()["config"]
        finish(c, db, first, template)
        second = send(c, ds, (SAMPLES/"monitor-4-drop.csv").read_bytes()).json()["id"]
        manual = dict(business_key=[0], columns=[dict(name="order_id", kind="string"),
                      dict(name="region", kind="string", required=True),
                      dict(name="amount", kind="decimal", required=True, minimum="0")])
        path = finish(c, db, second, manual)
        saved = c.get(path+"/schema").json()
        assert template["columns"][0]["required"] is True
        assert saved["config"]["columns"][0]["required"] is False
        rows = c.get(url).json()["items"]
        assert rows[0]["contract"] == rows[1]["contract"]
        for query in ("", "?baseline="+first):
            result = c.get(url+"/compare/"+second+query).raise_for_status().json()
            assert result["prior"] == first
            assert next(m for m in result["changes"] if m["name"] == "Accepted %")["delta"] == -40
            assert not any(f["source"] == "Declared" for f in result["findings"])
        assert c.get(path+"/schema").json() == saved


def test_composite_key_presence_normalizes_only_key_flags_after_reorder():
    before = Schema.model_validate(policy(0, 2))
    names = ["amount", "customer", "order_id"]
    after = drift.remap(before, names)
    after.columns[0].required = after.columns[2].required = False
    assert drift.canonical(before) == drift.canonical(after)
    assert drift.structural(before, names, after) == []
    assert not after.columns[0].required and not after.columns[2].required
    after.columns[0].exclude_min = False
    assert drift.canonical(before) != drift.canonical(after)
    assert [f["explanation"] for f in drift.structural(before, names, after)] == ["Changed exclude min"]
    after.columns[0].exclude_min = True
    after.columns[1].required = False
    assert drift.canonical(before) != drift.canonical(after)
    assert [(f["field"], f["explanation"]) for f in drift.structural(before, names, after)] == [
        ("customer", "Changed required")]
    after.columns[1].required = True
    after.business_key = [2]
    assert drift.canonical(before) != drift.canonical(after)
    assert any(f["field"] == "Identity" for f in drift.structural(before, names, after))


def test_sequence(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        ds = create(c)
        url = DATA+"/"+ds
        ids = []
        for i, file in enumerate(sorted(SAMPLES.glob("monitor-*.csv"))):
            ident = send(c, ds, file.read_bytes()).raise_for_status().json()["id"]
            ids.append(ident)
            preview = c.get(URL+"/"+ident+"/drift").raise_for_status().json()
            cfg = policy(0)
            cfg["columns"][1]["name"] = "region"
            if i == 2:
                assert preview["config"] is None
                assert {f["explanation"] for f in preview["findings"]} >= {
                    "Required column missing", "New column", "Sample type mismatch",
                    "Possible rename based on spelling"}
                cfg["columns"][1]["name"] = "regions"
                cfg["columns"].append(dict(name="channel", kind="string"))
            finish(c, db, ident, cfg)
        a, b, change, drop, recovery = ids
        compare = url+"/compare/"
        assert not c.get(compare+a).json()["changes"]
        assert not c.get(compare+b).json()["findings"]
        assert not c.get(compare+recovery+"?baseline="+a).json()["findings"]
        assert c.get(compare+a+"?baseline="+b).status_code == 404
        assert c.get(DATA+"/"+create(c, "Another")+"/compare/"+a).status_code == 404
        assert "Schema only" in c.get(compare+drop+"?baseline="+change).json()["note"]
        result = c.get(compare+drop).raise_for_status().json()
        assert result["prior"] == b
        assert {f["field"] for f in result["findings"]} >= {
            "Records", "Accepted %", "Duplicate %", "Missing %", "region", "amount"}
        assert any("variation" in f["explanation"] for f in result["findings"])
        assert next(x for x in result["changes"] if x["name"] == "Duplicate %")["relative"] is None
        first = c.get(url).json()["items"][0]
        portable = dict(name="Orders", format="source-v1", contract=first["contract"],
                        created_at=first["created_at"], source=first["source"])
        assert c.post(compare+drop, json=portable).json()["changes"][0]["delta"] == -40
        for bad in (dict(name="Else"), dict(source=first["source"] | {"accepted": 300}),
                    dict(source=first["source"] | {"missing": 1}),
                    dict(source=first["source"] | {"accepted": 0, "duplicates": 100}),
                    dict(source=first["source"] | {"cells": 299}),
                    dict(source=first["source"] | {"fields": ["private"]}),
                    dict(contract="0"*64),
                    dict(created_at="2100-01-01T00:00:00Z"), dict(rows=[])):
            assert c.post(compare+drop, json=portable | bad).status_code == 422


def test_concurrent_writes(settings):
    with lab() as (engine, _), browser(settings, engine) as c, ThreadPoolExecutor(2) as pool:
        c.post(SESSION)
        ds = create(c)
        key = uuid4()
        assert sorted(pool.map(lambda _: send(c, ds, key=key).status_code, range(2))) == [200, 201]
        assert list(pool.map(lambda _: c.post(RULES, json=ORDER).status_code, range(2))) == [200, 200]
        assert len(c.get(RULES).json()) == len(c.get(DATA+"/"+ds).json()["items"]) == 1


def test_inclusive_change_thresholds_and_near_misses():
    def sample(n, duplicates=0, accepted=None):
        if accepted is None:
            accepted = n-duplicates
        return dict(total=n, invalid=n-accepted-duplicates, accepted=accepted,
                    duplicates=duplicates, conflicts=0, missing=0, cells=n)

    def warnings(a, b):
        return [issue["field"] for issue in drift.changes(a, b)[1]]

    assert warnings(sample(90), sample(63)) == ["Records"]
    assert not warnings(sample(90), sample(64))
    assert warnings(sample(60, 4), sample(60, 7)) == ["Duplicate %"]
    assert not warnings(sample(60, 4), sample(60, 6))
    assert warnings(sample(60, accepted=11), sample(60, accepted=5)) == ["Accepted %"]
    assert not warnings(sample(60, accepted=11), sample(60, accepted=6))
    assert not warnings(sample(90), sample(39))


def test_field_thresholds_and_distinct_cap():
    def profile(values):
        p = drift.Profile(Schema.model_validate(policy()).columns[1])
        for value in values:
            p.add(value)
        return p

    def alerts(a, b):
        return drift.compare_fields({"region": profile(a)}, {"region": profile(b)}, [])[1]

    assert alerts([""]*5+["A"]*55, [""]*11+["A"]*49)[0]["field"] == "region"
    assert not alerts([""]*5+["A"]*55, [""]*10+["A"]*50)
    assert alerts(["A"]*40, ["A"]*26+["B"]*14)
    assert not alerts(["A"]*40, ["A"]*27+["B"]*13)
    capped = profile(map(str, range(512)))
    assert capped.summary()["distinct"] == 512
    capped.add("511")
    assert capped.summary()["distinct"] == 512
    capped.add("512")
    assert capped.summary()["distinct"] == "512+"


def test_zero_and_constant():
    m = dict(total=40, invalid=40, accepted=0, duplicates=0, conflicts=0, missing=0, cells=0)
    changes, warnings = drift.changes(m, m)
    assert changes[-1]["delta"] is None and not warnings
    a, b = [drift.Profile(Schema.model_validate(policy()).columns[2]) for _ in range(2)]
    for _ in range(40):
        a.add("0")
        b.add("50")
    assert drift.compare_fields({"amount": a}, {"amount": b}, [])[1]


def test_portable_rules_and_session_change(settings, db):
    with browser(settings, db) as c, browser(settings, db) as other:
        old = c.post(SESSION).json()["id"]
        other.post(SESSION)
        for path, body in [(RULES, ORDER), (DATA, {"name": "Orders"}), (RULES+"/import", ORDER)]:
            assert other.post(path+"?workspace_id="+old, json=body).status_code == 412
        file = (SAMPLES/"monitor-rules.json").read_bytes()
        headers = {"Content-Type": "application/json"}
        uri = RULES+"/import?workspace_id="+old
        c.post(uri, content=file, headers=headers).raise_for_status()
        assert c.post(uri, content=file.replace(b'{', b'{"name":"bad",', 1), headers=headers).status_code == 422
        assert c.post(uri, json=ORDER | dict(version=2)).status_code == 422
        assert not other.get(RULES).json()
        assert len(c.get(RULES).json()) == 1


def test_normalization_preserves_cross_rules_and_optional_null_drift():
    schema = Schema.model_validate(dict(columns=[dict(name=n, kind="decimal") for n in ("a", "b", "c")],
                                        comparisons=[dict(op="sum", columns=[0, 1, 2])], business_key=[2]))
    names = ["c", "b", "a"]
    moved = drift.remap(schema, names)
    assert moved.business_key == [0] and moved.comparisons[0].columns == [2, 1, 0]
    assert drift.canonical(moved) == drift.canonical(schema)
    assert drift.structural(schema, names, moved) == []
    rows = [["3", "", "4"]]*40
    assert drift.observed(schema, names, rows, [0, 0, 0])[0]["field"] == "b"
    moved.columns[0].minimum = "2"
    moved.business_key = [1]
    assert {f["field"] for f in drift.structural(schema, names, moved)} == {"c", "Identity"}
