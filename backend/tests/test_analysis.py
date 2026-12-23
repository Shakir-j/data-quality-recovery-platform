from datetime import timedelta
from types import SimpleNamespace
import json

import numpy as np
import sqlalchemy as sa

from app import analysis, detection, worker
from app.database import analysis as jobs
from app.validation import Schema
from test_sessions import SESSION, browser, db, isolated, settings
from test_imports import URL, factory_for
from test_reconciliation import finish, policy
from test_json_input import queue
from test_corrections import proposal, correct


def test_fences_and_group_fallback():
    x = np.arange(101, dtype=float)[:, None]
    scores, lo, hi, _ = detection.quartiles(x, np.array([[150.], [151.]]))
    assert (lo == 25).all() and (hi == 75).all()
    assert scores[0,0] == 1.5 and scores[1,0] > 1.5
    groups = np.array(["a"]*50+["b"]*51)
    s, _, _, local = detection.quartiles(x, np.array([[90.], [90.]]), groups, np.array(["a","c"]))
    assert local[:,0].tolist() == [True, False] and s[0,0] > 1.5 > s[1,0]


def test_features_and_repeatability():
    names = ["source","accountId","is_fraud","x","amount","units","flat","sparse","market","variety"]
    schema = Schema.model_validate(dict(business_key=[0], columns=[
        dict(name=n, kind="decimal" if i < 8 else "string") for i,n in enumerate(names)]))
    rows = [SimpleNamespace(ordinal=i+1, fields=list(map(str, [
        i%13, i%19, i%23, i, i%17 if i else "900000000000000000.01",
        i%9 if i else "", 1, i if i<30 else "", str(i%2), str(i)]))) for i in range(80)]
    a = detection.analyse(schema, rows)
    assert a == detection.analyse(schema, rows)
    assert a["features"] == ["amount","units"] and a["context"] == "market"
    assert a["methods"]["iqr"]["examples"][0]["value"] == "900000000000000000.01"
    assert a["methods"]["iqr"]["examples"][0]["reference_n"] == 80
    assert a["methods"]["context"]["examples"][0]["reference_n"] == 40
    assert "forest" in a["methods"] and sum(a["methods"]["forest"]["bands"]) == 80
    for r in rows:
        r.fields[4:6] = ["1","1"]
    assert "No suitable" in detection.analyse(schema, rows)["reason"]
    assert "40" in detection.analyse(schema, rows[:39])["reason"]


def test_csv_json_report_and_scope(settings, db):
    rows = [[str(i),"B" if i%2 else "A",str(i%15+1)] for i in range(60)]
    rows.extend([["61","A","999.00"],rows[0],["0","B","11"],["62","","20"]])
    raw = ("order_id,customer,amount\n"+"".join(",".join(r)+"\n" for r in rows)).encode()
    factory = factory_for(db)
    with browser(settings, db) as c, browser(settings, db) as other:
        c.post(SESSION)
        other.post(SESSION)
        csv = finish(c, db, raw)
        data = json.dumps([dict(zip(("order_id","customer","amount"), r)) for r in rows]).encode()
        path = queue(c, data, policy(0))
        assert c.post(path+"/analysis?revision=1").status_code == 409
        worker.run_once(factory)
        reports = []
        for p in (csv, path):
            url = p+"/analysis?revision=1"
            original = c.get(p+"/export?kind=reconciliation").content
            assert other.post(url).status_code == other.get(url).status_code == 404
            assert c.post(url).json() == c.post(url).json()
            assert analysis.run_once(factory) and not analysis.run_once(factory)
            report = c.get(url).json()["report"]
            assert report["accepted"] == 61 and report["flagged"] == 1
            assert c.get(p+"/export?kind=reconciliation").content == original
            reports.append(report)
        assert reports[0] == reports[1]
        assert reports[0]["methods"]["iqr"]["examples"][0]["reference_n"] == 61
        # Transaction timestamps tie in this fixture. History breaks ties by UUID.
        def flags():
            return {URL+"/"+row["id"]: (row["revision"], row["flagged"])
                    for row in c.get(URL).raise_for_status().json()["items"]}

        assert flags() == {csv: (1, 1), path: (1, 1)}
        correct(c, path, proposal(64,1,"B"))
        assert c.get(url).json()["report"] == reports[0]
        assert flags() == {csv: (1, 1), path: (2, None)}


def test_feature_caps_missing_markers_and_leakage():
    columns = ["idx","userID","orderid","target","anomalyScore","SKU","record_no","Unnamed: 0"]
    columns += [f"measure{i}" for i in range(12)]
    schema = Schema.model_validate(dict(business_key=[], columns=[
        dict(name=n, kind="integer", markers=["NA"]) for n in columns]))
    rows = [SimpleNamespace(ordinal=i+1, fields=[str(i%9) if i else "NA"]*len(columns))
            for i in range(60)]
    report = detection.analyse(schema, rows)
    assert report["features"] == columns[8:16]
    assert all(m["scored"] == sum(m["bands"]) == 59 for m in report["methods"].values())
    assert report["flagged"] == 0


def test_correction_fences_running_worker(settings, db):
    factory = factory_for(db)
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db)
        url = path+"/analysis?revision=1"
        c.post(url).raise_for_status()
        job = analysis.claim(factory)
        assert analysis.claim(factory) is None
        correct(c, path, proposal(5,2,"15"))
        assert not analysis.publish(factory, job, {"flagged":1})
        assert c.get(url).json()["status"] == "cancelled"
        assert c.post(url).status_code == 409
        c.post(path+"/analysis?revision=2").raise_for_status()
        assert analysis.run_once(factory)
        assert c.get(path+"/analysis?revision=2").json()["report"]["reason"]
        assert c.get(URL).json()["items"][0]["insufficient"]


def test_failure_retry_and_export(settings, db, monkeypatch):
    factory = factory_for(db)
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db)
        url = path+"/analysis?revision=1"
        c.post(url).raise_for_status()
        job = analysis.claim(factory)
        def expire():
            db.execute(jobs.update().values(updated_at=sa.func.now()-timedelta(seconds=120)))
        expire()
        assert not analysis.publish(factory, job, {"flagged":0})
        def crash(*args):
            raise ConnectionError("private detail")
        monkeypatch.setattr(detection, "analyse", crash)
        analysis.run_once(factory)
        assert c.get(url).json()["status"] == "retry" and not analysis.run_once(factory)
        expire()
        analysis.run_once(factory)
        state = c.get(url).json()
        assert state["status"] == "failed" and state["report"] is None and "private" not in str(state)
        assert c.get(path+"/export?kind=accepted").status_code == 200
        assert c.post(url+"&retry_generation=1").json()["generation"] == 2
        assert c.post(url+"&retry_generation=1").json()["generation"] == 2
        assert analysis.claim(factory).attempt == 1
        assert not analysis.publish(factory, job, {"flagged":1})
