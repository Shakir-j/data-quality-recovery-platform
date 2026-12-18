import csv
from datetime import timedelta
from io import StringIO
from pathlib import Path

import pytest
import sqlalchemy as sa

from app.database import chunks, configs, findings, jobs, versions
from app.worker import claim, process, publish, prepare
from test_imports import factory_for, upload, URL
from test_sessions import SESSION, browser, db, isolated, settings

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"
EXPECTED = {
    2: ["c1.REQUIRED", "c2.MINIMUM", "c4.INVALID_DATE"],
    3: ["c2.INVALID_INTEGER"], 4: ["c3.INVALID_DECIMAL"],
    5: ["c3.SCALE", "c6.NOT_ALLOWED"], 6: ["c4.INVALID_DATE"],
    7: ["x0.GE"], 8: ["x1.SUM"], 9: ["row.WIDTH"],
}


@pytest.fixture(autouse=True)
def validation_era_drafts(monkeypatch):
    from app import imports as routes
    from app.validation import VALIDATION
    monkeypatch.setattr(routes, "UPLOAD_SETTINGS", VALIDATION)


def demo():
    return {"columns": [
        dict(name="id", kind="string", required=True, format="digits"),
        dict(name="customer", kind="string", trim=True, required=True),
        dict(name="quantity", kind="integer", minimum="1"),
        dict(name="price", kind="decimal", minimum="0", precision=6, scale=2),
        *[dict(name=n, kind="date", format="YYYY-MM-DD") for n in ("start", "end")],
        dict(name="status", kind="string", allowed=["Open", "Closed"]),
        *[dict(name=n, kind="decimal") for n in ("subtotal", "tax", "total")],
        dict(name="notes", kind="string"),
    ], "comparisons": [dict(op="ge", columns=[5, 4]), dict(op="sum", columns=[9, 7, 8])]}


def save(client, path, config, token=None):
    return client.put(path + "/schema", json={"config_digest": token, "config": config})


def start(client, path, token):
    return client.post(path + "/start", params={"config_digest": token})


def create(client, raw, config):
    path = URL + "/" + upload(client, raw).json()["id"]
    result = save(client, path, config)
    assert result.status_code == 200, result.text
    assert start(client, path, result.json()["config_digest"]).status_code == 202
    return path


def parsed(data):
    return list(csv.reader(StringIO(data.decode("utf-8-sig"), newline="")))


@pytest.mark.parametrize("sample", ["validation-clean", "validation-issues", "orders-100"])
def test_sample(sample, db, settings):
    raw = (SAMPLES / (sample + ".csv")).read_bytes()
    header, *rows = parsed(raw)
    expected = EXPECTED if sample == "validation-issues" else {}
    with browser(settings, db) as c:
        c.post(SESSION)
        path = URL + "/" + upload(c, raw).json()["id"]
        suggested = c.get(path + "/schema").json()
        assert suggested["suggestions"][0]["kind"] == "string"
        assert suggested["config_digest"] is None
        cfg = demo() if sample != "orders-100" else {"columns": [
            {k: col[k] for k in ("name", "kind", "format")} for col in suggested["suggestions"]]}
        result = save(c, path, cfg)
        assert result.status_code == 200, result.text
        token = result.json()["config_digest"]
        assert start(c, path, token).status_code == 202
        factory = factory_for(db)
        process(factory, claim(factory))
        summary = c.get(path + "/summary").json()
        assert summary["valid"] == len(rows) - len(expected)
        assert summary["invalid"] == len(expected)
        assert summary["finding_count"] == sum(map(len, expected.values()))
        assert summary["pass_percent"] == (20 if expected else 100)
        assert summary["total"] == len(rows) == summary["valid"] + summary["invalid"]
        if expected:
            assert summary["missing"][1] == 1
            assert summary["invalid_by_column"] == [0, 1, 2, 2, 3, 1, 1, 1, 1, 1, 0]
            assert c.get(path + "/findings?rule=c4.INVALID_DATE&limit=1&offset=1").json()["items"][0]["ordinal"] == 6
            assert c.get(path + "/findings?rule=bad").status_code == 422
        report = c.get(path + "/export?kind=findings").json()
        assert report["summary"] == summary
        assert {r["ordinal"]: r["issues"] for r in report["records"]} == expected
        for category in ("invalid", "valid"):
            wanted = [i for i in range(1, len(rows)+1) if (i in expected) == (category == "invalid")]
            found = []
            for offset in range(0, max(len(wanted), 1), 20):
                page = c.get(path + f"/results?outcome={category}&limit=20&offset={offset}").json()
                assert page["total"] == len(wanted)
                found.extend(page["items"])
            assert [r["ordinal"] for r in found] == wanted
            assert [r["fields"] for r in found] == [rows[i-1] for i in wanted]
            assert all(r["outcome"] == category for r in found)
            exported = parsed(c.get(path + "/export?kind=" + category).content)
            assert exported == [header] + [["'" + v if v in ("-1", "=2+2") else v for v in rows[i-1]] for i in wanted]
        for i, keys in expected.items():
            row = c.get(path + f"/results/{i}").json()
            assert row["fields"] == rows[i-1] and list(row["issues"]) == keys
        assert db.scalar(sa.select(chunks.c.payload)) == raw


def test_concurrency_and_freeze(settings, db):
    with browser(settings, db) as a, browser(settings, db) as b:
        a.post(SESSION)
        b.post(SESSION)
        path = URL + "/" + upload(a, b"id,n\n01,0\n02,1\n").json()["id"]
        cfg = dict(columns=[dict(name="id", kind="string"), dict(name="n", kind="integer")])
        endpoint = path + "/schema"
        assert a.post(path + "/start").status_code == 409
        assert a.put(endpoint, json={"config": cfg}).status_code == 422
        oversized = a.put(endpoint, content=b" " * 131073, headers={"content-type": "application/json"})
        assert oversized.status_code == 413 and "SCHEMA_TOO_LARGE" in oversized.text
        assert a.put(endpoint, content=b'{"config":{},"config":{}}',
                     headers={"content-type": "application/json"}).status_code == 422
        assert save(a, path, demo()).status_code == 422
        assert save(a, path, cfg | {"comparisons": [dict(columns=[0, 1], op="lt")]}).status_code == 422
        assert save(b, path, cfg).status_code == 404
        original = save(a, path, cfg).json()["config_digest"]
        assert len(original) == 64
        assert save(a, path, cfg).status_code == 409
        assert a.get(endpoint).json()["config_digest"] == original
        cfg["columns"][1]["minimum"] = "1"
        latest = save(a, path, cfg, original).json()["config_digest"]
        assert latest != original
        assert save(a, path, cfg, original).status_code == 409
        assert start(a, path, original).status_code == 409
        assert start(b, path, latest).status_code == 404
        for _ in range(2):
            assert start(a, path, latest).status_code == 202
        assert db.scalar(sa.select(sa.func.count()).select_from(jobs)) == 1
        assert a.get(endpoint).json()["frozen"]
        assert save(a, path, cfg, latest).status_code == 409
        for statement in (configs.update().values(definition={}), jobs.update().values(config_digest=None),
                          configs.delete()):
            with pytest.raises(sa.exc.DBAPIError), db.begin_nested():
                db.execute(statement)
        for suffix in ("/summary", "/findings", "/export?kind=invalid", "/results/1"):
            assert a.get(path + suffix).status_code == 409
        factory = factory_for(db)
        process(factory, claim(factory))
        for suffix in ("/schema", "/summary", "/findings", "/export?kind=findings", "/results/1"):
            assert b.get(path + suffix).status_code == 404
        assert start(a, path, latest).json()["status"] == "completed"


def test_findings_rollback_and_resume(settings, db):
    factory = factory_for(db)
    raw = b'n,t\n' + b'-1,"a\nb"\n1,good\n' * 301
    cfg = dict(columns=[dict(name="n", kind="integer", minimum="0"), dict(name="t", kind="string")])
    with browser(settings, db) as c:
        c.post(SESSION)
        ref = create(c, raw, cfg)
        process(factory, claim(factory))
        path = create(c, raw, cfg)
        job = claim(factory)
        db.exec_driver_sql("ALTER TABLE findings ADD CONSTRAINT injected CHECK (false) NOT VALID")
        with pytest.raises(sa.exc.IntegrityError):
            process(factory, job)
        for table in (findings, versions):
            assert db.scalar(sa.select(sa.func.count()).where(table.c.import_id == job.import_id)) == 0
        assert db.execute(sa.select(jobs.c.profile, jobs.c.checkpoint, jobs.c.rejected)
                          .where(jobs.c.import_id == job.import_id)).one() == (None, 0, 0)
        db.exec_driver_sql("ALTER TABLE findings DROP CONSTRAINT injected")

        def interrupt(n):
            assert n in (250, 500)
            raise InterruptedError

        for i in (250, 500):
            with pytest.raises(InterruptedError):
                process(factory, job, after_commit=interrupt)
            assert c.get(path).json()["checkpoint"] == i
            db.execute(jobs.update().where(jobs.c.import_id == job.import_id)
                       .values(updated_at=sa.func.now() - timedelta(seconds=90)))
            old, job = job, claim(factory)
            assert not publish(factory, old, i, prepare([["bogus"]], old, i, 2), False)
        process(factory, job)
        assert job.attempt == 3
        assert c.get(path + "/summary").json()["finding_count"] == 301
        for suffix in ("/summary", "/export?kind=valid", "/export?kind=invalid"):
            assert c.get(path + suffix).content == c.get(ref + suffix).content
        reports = [c.get(p + "/export?kind=findings").json() for p in (ref, path)]
        assert reports[0].pop("import_id") != reports[1].pop("import_id")
        assert reports[0] == reports[1]
        for i in range(0, 602, 50):
            assert c.get(path + f"/results?limit=50&offset={i}").json() == c.get(
                ref + f"/results?limit=50&offset={i}").json()


def test_incompatible_config_fails_closed(settings, db, monkeypatch):
    with browser(settings, db) as c:
        c.post(SESSION)
        path = create(c, b"x\n1\n", dict(columns=[dict(name="x", kind="integer")]))
        factory = factory_for(db)
        from app.validation import Schema
        monkeypatch.setattr(Schema, "fingerprint", lambda self: "f" * 64)
        process(factory, claim(factory))
        assert c.get(path).json()["status"] == "failed"
        assert c.get(path + "/export").status_code == 409


def test_demo_without_minimum(settings, db):
    cfg = demo()
    del cfg["columns"][2]["minimum"]
    with browser(settings, db) as client:
        client.post(SESSION)
        path = create(client, (SAMPLES / "validation-issues.csv").read_bytes(), cfg)
        factory = factory_for(db)
        process(factory, claim(factory))
        summary = client.get(path + "/summary").json()
        assert [summary[k] for k in ("total", "valid", "invalid", "finding_count", "pass_percent")] == [
            10, 2, 8, 10, 20]
        row = client.get(path + "/results/2").json()
        assert row["fields"][2] == "-1"
        assert list(row["issues"]) == ["c1.REQUIRED", "c4.INVALID_DATE"]


def test_direct_schema_guards(settings, db):
    with browser(settings, db) as client:
        client.post(SESSION)
        path = URL + "/" + upload(client, b"a,b\n1,2\n").json()["id"]
        a = dict(name="a", kind="integer", minimum="10")
        b = dict(name="b", kind="integer", maximum="5")
        token = save(client, path, dict(columns=[a, b])).json()["config_digest"]
        for bad in [dict(columns=[a | {"minimum": "1.5"}, b]),
                    dict(columns=[a | {"scale": 1}, b]),
                    dict(columns=[a | {"minimum": 10}, b]),
                    dict(columns=[a | {"kind": "boolean", "minimum": None, "format": "1/0",
                                       "markers": ["1", "0"], "required": True}, b]),
                    dict(columns=[a, b], comparisons=[dict(columns=[0, 1], op="le")]),
                    dict(columns=[a, b], comparisons=[dict(columns=[0, 1], op="eq")])]:
            assert save(client, path, bad, token).status_code == 422, bad
            assert client.get(path + "/schema").json()["config_digest"] == token
        assert save(client, path, dict(columns=[a, b], comparisons=[dict(columns=[0, 1], op="gt")]),
                    token).status_code == 200
