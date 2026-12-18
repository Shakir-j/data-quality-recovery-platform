from datetime import timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa

from app import reconciliation as match
from app.database import configs, findings, jobs, versions
from app.validation import Schema
from app.worker import claim, prepare, process, publish
from test_imports import factory_for, upload, URL
from test_schema_api import create, parsed, save, start
from test_sessions import SESSION, browser, db, isolated, settings

DEMO = (Path(__file__).resolve().parents[2] / "data/samples/reconciliation-demo.csv").read_bytes()
EXPECTED = {"accepted": [1, 2, 6, 8, 10], "duplicate": [3, 7, 11],
            "conflict": [4, 9], "invalid": [5, 12]}
LINKS = {3: 1, 4: 1, 7: 2, 9: 6, 11: 10}


def policy(*key):
    return dict(columns=[dict(name="order_id", kind="string", required=True),
                         dict(name="customer", kind="string", required=True),
                         dict(name="amount", kind="decimal", minimum="0", exclude_min=True, required=True)],
                business_key=list(key))


def finish(client, db, raw=DEMO, cfg=None):
    path = create(client, raw, cfg or policy(0))
    factory = factory_for(db)
    process(factory, claim(factory))
    assert client.get(path).json()["status"] == "completed"
    return path


def test_demo_references_exports_and_workspace(db, settings):
    header, *rows = parsed(DEMO)
    with browser(settings, db) as c, browser(settings, db) as other:
        c.post(SESSION)
        other.post(SESSION)
        path = finish(c, db)
        stats = c.get(path + "/summary").json()
        assert [stats[k] for k in ("total", "valid", "finding_count", "pass_percent",
                                  "accepted_percent", "duplicate_percent", "conflict_percent")] == [
            12, 10, 2, 83.33, 41.67, 25, 16.67]
        report = c.get(path + "/export?kind=reconciliation").json()
        assert report["summary"] == stats and report["business_key"] == [0]
        assert [r["fields"] for r in report["records"]] == rows
        for outcome, numbers in EXPECTED.items():
            result = c.get(path + "/results?outcome=" + outcome).json()
            assert stats[outcome] == result["total"] == len(numbers)
            assert [r["ordinal"] for r in result["items"]] == numbers
            exported = parsed(c.get(path + "/export?kind=" + outcome).content)
            assert exported == [header] + [[("'" + s if s.startswith("-") else s)
                                           for s in rows[i-1]] for i in numbers]
            for n in numbers:
                record = c.get(path + f"/results/{n}").json()
                entry = report["records"][n-1]
                assert record["outcome"] == entry["outcome"] == outcome
                assert record.get("related_ordinal") == entry.get("related_ordinal") == LINKS.get(n)
                if n in LINKS:
                    assert record["original"] == rows[LINKS[n]-1]
                    assert record["related_valid_from"] == entry["related_valid_from"] == 1
                    assert entry["differences"] == record["differences"] == {4: [2], 9: [1]}.get(n, [])
        assert c.get(path + "/export").content == c.get(path + "/export?kind=accepted").content
        assert c.get(path + "/export?kind=valid").status_code == 422
        for suffix in ("/summary", "/results/4", "/results?outcome=duplicate", "/export?kind=reconciliation"):
            assert other.get(path + suffix).status_code == 404


def test_key_and_confirmation(db, settings):
    with browser(settings, db) as c:
        c.post(SESSION)
        path = URL + "/" + upload(c, DEMO).json()["id"]
        for key in ((0, 0), (3,), (True,), (-1,)):
            assert save(c, path, policy(*key)).status_code == 422
        token = save(c, path, policy()).json()["config_digest"]
        latest = save(c, path, policy(0, 1), token).json()["config_digest"]
        assert latest != token
        assert save(c, path, policy(), token).status_code == start(c, path, token).status_code == 409
        assert start(c, path, latest).status_code == start(c, path, latest).status_code == 202
        assert save(c, path, policy(), latest).status_code == 409
        assert c.get(path + "/schema").json()["config"]["business_key"] == [0, 1]
        with pytest.raises(sa.exc.DBAPIError), db.begin_nested():
            db.execute(configs.update().values(definition={}))


def test_typed_canonical():
    schema = Schema.model_validate(dict(columns=[
        dict(name="id", kind="string"), dict(name="a", kind="decimal"),
        dict(name="b", kind="boolean", format="yes/no"), dict(name="x", kind="string", trim=True),
        dict(name="d", kind="date", format="DD/MM/YYYY"), dict(name="t", kind="datetime", format="YYYY-MM-DD HH:mm:ss"),
        dict(name="missing", kind="string", markers=["NA"]), dict(name="i", kind="integer")]))
    raw = ["001", "10.000", "YES", " hello ", "01/02/2025", "2025-02-01 12:03:04", "NA", "-0"]
    canonical = match.canonical(schema, raw)
    assert canonical == match.canonical(schema, ["001", "10.0", "yes", "hello", *raw[4:6], "", "+0"])
    assert canonical[4][1] == "2025-02-01"
    assert canonical != match.canonical(schema, ["1", *raw[1:]])
    assert canonical != match.canonical(schema, ["001", "10." + "0"*34 + "1", *raw[2:]])
    assert match.fingerprint((("string","1"),)) != match.fingerprint((("integer","1"),))


@pytest.mark.parametrize("key,expected", [
    ([], ["accepted", "accepted", "duplicate", "accepted", "duplicate", "invalid", "invalid"]),
    ([0], ["accepted", "accepted", "duplicate", "conflict", "conflict", "invalid", "invalid"]),
    ([0,1], ["accepted", "accepted", "duplicate", "conflict", "conflict", "invalid", "invalid"]),
])
def test_collisions_composite_and_precedence(db, settings, monkeypatch, key, expected):
    raw = DEMO.splitlines()[0] + b"\nab,c,1\na,bc,1\nab,c,1.0\nab,c,2\nab,c,2\n,,bad\nab,c,-1\n"
    monkeypatch.setattr(match, "fingerprint", lambda k: b"z"*32)
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db, raw, policy(*key))
        records = c.get(path + "/results").json()["items"]
        assert [r["outcome"] for r in records] == expected
        assert records[4]["related_ordinal"] == (1 if key else 4)
        issues = c.get(path + "/results/6").json()["issues"]
        assert len(issues) == 3
        assert ("c0.MISSING_KEY" in issues) == bool(key)
        assert c.get(path + "/summary").json()["finding_count"] == 4


def test_reference_integrity(db, settings):
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db)
        assert c.get(path + "/results/4").json()["related_ordinal"] == 1
        for ordinal, change in [
            (3, dict(related_ordinal=3)), (3, dict(related_valid_from=2)),
            (4, dict(related_ordinal=3)), (7, dict(related_ordinal=5)),
            (7, dict(related_ordinal=4)), (1, dict(outcome="invalid", match_hash=None)),
            (7, dict(related_ordinal=None)), (1, dict(related_ordinal=2))]:
            with pytest.raises(sa.exc.IntegrityError), db.begin_nested():
                db.execute(versions.update().where(versions.c.ordinal == ordinal).values(**change))
        with pytest.raises(sa.exc.IntegrityError), db.begin_nested():
            db.execute(jobs.update().values(conflicts=20))


def test_group_collisions_and_import_scope(settings, db, monkeypatch):
    monkeypatch.setattr(match, "fingerprint", lambda key: b"0"*32)
    rows = [f"{i},C,1" for i in range(1,251)] + ["250,C,1.00", "1,D,1", "251,C,1", "1,D,1"]
    raw = DEMO.splitlines()[0] + b"\n" + "\n".join(rows).encode()
    with browser(settings, db) as c:
        c.post(SESSION)
        for _ in range(2):
            path = finish(c, db, raw)
            tail = c.get(path + "/results?offset=250").json()["items"]
            assert [(r["outcome"],r.get("related_ordinal")) for r in tail] == [
                ("duplicate",250), ("conflict",1), ("accepted",None), ("conflict",1)]
            assert c.get(path + "/summary").json()["accepted"] == 251


def test_atomic_replay(settings, db):
    rows = [f"{i},C,1" for i in range(1,251)] + ["1,C,1.0","1,D,2","2,D,-1"] * 100
    raw = DEMO.splitlines()[0] + b"\n" + "\n".join(rows).encode()
    factory = factory_for(db)
    with browser(settings, db) as c:
        c.post(SESSION)
        reference = finish(c, db, raw)
        path = create(c, raw, policy(0))
        job = claim(factory)
        def interrupt(n):
            assert n == 250
            raise InterruptedError
        with pytest.raises(InterruptedError):
            process(factory, job, after_commit=interrupt)
        db.execute(jobs.update().where(jobs.c.import_id == job.import_id)
                   .values(updated_at=sa.func.now() - timedelta(seconds=90)))
        old, job = job, claim(factory)
        assert not publish(factory, old, 250, prepare([["a"]], old, 250, 3), False)
        db.exec_driver_sql("ALTER TABLE findings ADD CONSTRAINT injected CHECK (false) NOT VALID")
        with pytest.raises(sa.exc.IntegrityError):
            process(factory, job)
        db.exec_driver_sql("ALTER TABLE findings DROP CONSTRAINT injected")
        assert c.get(path + "/export?kind=reconciliation").status_code == 409
        assert db.scalar(sa.select(sa.func.count()).where(versions.c.import_id == job.import_id)) == 250
        assert db.execute(sa.select(jobs.c.checkpoint,jobs.c.duplicates,jobs.c.conflicts,jobs.c.rejected)
                          .where(jobs.c.import_id == job.import_id)).one() == (250,0,0,0)
        process(factory, job)
        assert c.get(path + "/results/251").json()["related_ordinal"] == 1
        for kind in ("duplicate","conflict","accepted","invalid","reconciliation","findings"):
            a,b = [c.get(p + "/export?kind=" + kind) for p in (reference,path)]
            assert a.status_code == b.status_code == 200
            if kind in ("reconciliation","findings"):
                assert a.json() | {"import_id":None} == b.json() | {"import_id":None}
            else:
                assert a.content == b.content
        assert c.get(path + "/summary").json()["finding_count"] == 100


def test_limit_and_query_count(settings, db):
    raw = DEMO.splitlines()[0] + b"\n" + b"1,first,1\n" + b"2,other,2\n"*9998 + b"1,first,1.00\n"
    lookups = []
    def observe(conn, cursor, statement, params, context, many):
        if "record_versions.match_hash IN" in statement:
            lookups.append(statement)
    sa.event.listen(db, "before_cursor_execute", observe)
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db, raw, policy())
        assert len(lookups) == 39
        assert c.get(path + "/results/10000").json()["related_ordinal"] == 1
        assert c.get(path + "/summary").json()["duplicate"] == 9998


def test_optional_key_and_typed_exports(db, settings):
    cfg = policy(0,1)
    cfg["columns"][1].update(required=False, markers=["NA"], trim=True)
    raw = DEMO.splitlines()[0] + '\n01,"É\nA",1\n01," É\nA ",1.0\n01,NA,2\n01,B,1\n1,B,1\n01,B,3\n'.encode()
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db, raw, cfg)
        assert list(c.get(path + "/results/3").json()["issues"]) == ["c1.MISSING_KEY"]
        assert c.get(path + "/results/6").json()["related_ordinal"] == 4
        assert c.get(path + "/summary").json()["accepted"] == 3
        assert parsed(c.get(path + "/export?kind=duplicate").content)[1] == ["01"," É\nA ","1.0"]


def test_business_key_implies_required_and_submission_replay(db, settings):
    from uuid import uuid4
    with browser(settings, db) as c:
        c.post(SESSION)
        key = uuid4()
        raw = b"flag\n1\n0\n"
        path = URL + "/" + upload(c, raw, key=key).json()["id"]
        cfg = dict(columns=[dict(name="flag",kind="boolean",format="1/0",markers=["0","1"])],
                   business_key=[0])
        assert save(c, path, cfg).status_code == 422
        cfg["columns"][0]["markers"] = []
        token = save(c, path, cfg).json()["config_digest"]
        assert start(c,path,token).status_code == 202
        assert c.get(URL + "?completed_only=true").json()["total"] == 0
        factory = factory_for(db)
        process(factory, claim(factory))
        replay = upload(c, raw, key=key)
        assert replay.status_code == 200 and replay.json()["config_digest"] == token
        assert c.get(URL + "?completed_only=true").json()["total"] == 1
        assert c.get(path + "/summary").json()["accepted"] == 2
