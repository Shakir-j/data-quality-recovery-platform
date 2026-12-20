from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from time import perf_counter
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app.database import corrections, findings, jobs, versions
from app.worker import claim, process
from check_restart import lab, submit
from test_imports import factory_for
from test_reconciliation import finish, policy
from test_sessions import SESSION, browser, db, isolated, settings

DATA = (Path(__file__).resolve().parents[2] / "data/samples/corrections-demo.csv").read_bytes()


def proposal(n, i, text, revision=1):
    return dict(ordinal=n, revision=revision, changes=[dict(column=i, value=text)])


def review(c, path, data):
    preview = c.post(path + "/corrections/preview", json=data).raise_for_status().json()
    return dict(json=data | {"preview_digest": preview["preview_digest"]},
                headers={"Idempotency-Key": str(uuid4())}), preview


def correct(c, path, data):
    body, preview = review(c, path, data)
    assert c.post(path + "/corrections/approve", **body).raise_for_status().json() == {
        "revision": data["revision"] + 1, "ordinal": data["ordinal"]}
    return preview


def test_anchor_and_revision_history(settings, db):
    with browser(settings, db) as c, browser(settings, db) as other:
        c.post(SESSION)
        other.post(SESSION)
        path = finish(c, db, DATA)
        root = path + "/corrections"
        original = c.get(path + "/export?kind=reconciliation").json()
        for n in (2, 7):
            assert c.post(root + "/preview", json=proposal(n, 0, "x")).status_code == 409
        req, preview = review(c, path, proposal(1, 2, "10.0"))
        assert preview["outcome"] == "duplicate" and preview["related_ordinal"] == 2
        assert c.get(root).json() == []
        assert other.post(root + "/approve", **req).status_code == 404
        assert other.get(root).status_code == 404
        bad = req["json"] | {"changes": [{"column": 2, "value": "44"}]}
        assert c.post(root + "/approve", json=bad, headers=req["headers"]).status_code == 409
        assert c.post(root + "/approve", **req).json()["revision"] == 2
        assert c.post(root + "/approve", json=bad, headers=req["headers"]).status_code == 409
        assert c.post(root + "/preview", json=proposal(5, 1, "C")).status_code == 409
        assert correct(c, path, proposal(4, 0, "0005", 2))["outcome"] == "accepted"
        assert correct(c, path, proposal(5, 2, "-2", 3))["outcome"] == "invalid"
        assert c.get(path + "/summary").json()["finding_count"] == 2
        assert correct(c, path, proposal(5, 1, "C", 4))["outcome"] == "invalid"
        assert correct(c, path, proposal(5, 2, "30", 5))["outcome"] == "accepted"
        assert c.post(root + "/approve", **req).json()["revision"] == 2
        assert c.get(path + "/export?kind=reconciliation&revision=1").json() == original
        assert c.get(path + "/results/1").json()["uploaded"] == ["0001", "A", "-1"]
        assert c.get(path + "/findings?revision=4").json()["items"][0]["fields"] == ["0003", "", "-2"]
        assert c.get(path + "/summary?revision=4").json()["finding_count"] == 2
        assert c.get(path + "/summary").json()["accepted"] == 5
        assert c.get(path + "/results?revision=7").status_code == 409
        assert c.get(path + "/export?kind=invalid").content.count(b"\n") == 1
        history = c.get(root).json()
        assert [r["revision"] for r in history] == [6, 5, 4, 3, 2]
        assert history[0]["before"] == ["0003", "C", "-2"]
        assert db.scalar(sa.select(sa.func.count()).select_from(versions)) == 12
        with pytest.raises(sa.exc.IntegrityError), db.begin_nested():
            db.execute(versions.update().where(versions.c.ordinal == 2).values(fields=["changed"]))
        with pytest.raises(sa.exc.IntegrityError), db.begin_nested():
            db.execute(jobs.update().values(revision=7))


def test_corrected_anchors_and_width(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db, DATA + b"0005,B,-4\nshort\n")
        assert c.post(path+"/corrections/preview", json=proposal(9, 0, "ok")).status_code == 409
        correct(c, path, proposal(4, 0, "0005"))
        change = correct(c, path, proposal(8, 2, "40", 2))
        assert change["outcome"] == "conflict" and change["related_valid_from"] == 2
        assert correct(c, path, proposal(8, 2, "25", 3))["outcome"] == "duplicate"
        assert c.get(path + "/results/8").json()["related_ordinal"] == 4
        assert c.get(path + "/summary").json()["invalid"] == 3
        assert correct(c, path, proposal(1, 2, "15", 4))["outcome"] == "conflict"
        assert correct(c, path, proposal(1, 0, "0007", 5))["outcome"] == "accepted"


def test_cross_column_and_full_record(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        config = dict(columns=[dict(name=n, kind="integer") for n in ("a","b","sum")],
                      comparisons=[dict(op="sum", columns=[2, 0, 1])])
        path = finish(c, db, b"a,b,sum\n1,2,3\n1,2,5\n", config)
        assert correct(c, path, proposal(2, 2, "3"))["outcome"] == "duplicate"
        stats = c.get(path + "/summary").json()
        assert stats["invalid_by_column"] == [0, 0, 0] and stats["finding_count"] == 0


def test_approval_rollback(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db, DATA)
        body, _ = review(c, path, proposal(1, 2, "-2"))
        db.exec_driver_sql("ALTER TABLE jobs ADD CONSTRAINT stop_revision CHECK (revision=1)")
        assert c.post(path + "/corrections/approve", **body).status_code == 500
        assert c.get(path).json()["revision"] == 1
        for table, count in ((versions,7), (findings,2), (corrections,0)):
            assert db.scalar(sa.select(sa.func.count()).select_from(table)) == count
        db.exec_driver_sql("ALTER TABLE jobs DROP CONSTRAINT stop_revision")
        assert c.post(path + "/corrections/approve", **body).json()["revision"] == 2


@pytest.mark.parametrize("same", [True, False])
def test_concurrent_approvals(settings, same):
    with lab() as (engine, _), browser(settings, engine) as c:
        c.post(SESSION)
        path = submit(c)
        factory = sessionmaker(engine)
        process(factory, claim(factory))
        req, _ = review(c, path, proposal(253, 1, "C"))
        second = req if same else review(c, path, proposal(254, 2, "30"))[0]
        barrier = Barrier(2)

        def apply(body):
            barrier.wait(timeout=10)
            return c.post(path + "/corrections/approve", **body).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(apply, [req, second])) == [200, 200 if same else 409]
        assert c.get(path).json()["revision"] == 2
        assert len(c.get(path + "/corrections").json()) == 1


def test_selective_vs_full_recomputation(settings, db, monkeypatch):
    from app.reconciliation import canonical, identity
    from app.validation import Schema, Validator
    from check_restart import POLICY

    with browser(settings, db) as c:
        c.post(SESSION)
        path = submit(c)
        factory = factory_for(db)
        process(factory, claim(factory))
        inputs = db.execute(sa.select(versions).order_by(versions.c.ordinal)).mappings().all()
        source = [dict(r) for r in inputs]
        changes = [proposal(253, 1, "Client, A\nNorth"), proposal(252, 0, "0500", 2),
                   proposal(254, 2, "20", 3)]
        checked = []
        group = Validator.group

        def observe(self, rows):
            checked.extend(row["ordinal"] for row in rows)
            return group(self, rows)

        with monkeypatch.context() as patch:
            patch.setattr(Validator, "group", observe)
            start = perf_counter()
            for data in changes:
                correct(c, path, data)
            elapsed = perf_counter() - start
        assert set(checked) == {252,253,254}
        assert db.scalar(sa.select(sa.func.count()).select_from(versions)) == 1003
        for edit in changes:
            row = source[edit["ordinal"]-1]
            row["fields"] = row["fields"].copy()
            row["fields"][edit["changes"][0]["column"]] = edit["changes"][0]["value"]
            row["valid_from"] = edit["revision"]+1
        # Independent full pass in order of admission, without fingerprints or SQL matching.
        schema = Schema.model_validate(POLICY)
        start = perf_counter()
        issues, profile = Validator(schema).group(source)
        anchors = {}
        expected = {}
        for row in sorted(source, key=lambda r: (r["valid_from"], r["ordinal"])):
            n = row["ordinal"]
            if row["outcome"] == "invalid":
                expected[n] = ("invalid", None, None)
                continue
            values = canonical(schema, row["fields"])
            key = identity(schema, values)
            if key in anchors:
                prior, ordinal, rev = anchors[key]
                expected[n] = ("duplicate" if prior == values else "conflict", ordinal, rev)
            else:
                anchors[key] = (values, n, row["valid_from"])
                expected[n] = ("accepted", None, None)
        full = perf_counter() - start
        report = c.get(path + "/export?kind=reconciliation").json()
        assert len(report["records"]) == 1000
        for r in report["records"]:
            assert (r["outcome"], r.get("related_ordinal"), r.get("related_valid_from")) == expected[r["ordinal"]]
        assert all(report["summary"][k] == v for k,v in profile.items())
        assert report["summary"]["invalid"] == len(issues)
        print(f"Selective preview+approval {elapsed:.4f}s, {len(checked)} value sets checked, "
              f"full in-memory comparison {full:.4f}s")
