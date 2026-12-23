from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import perf_counter
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app import analysis, retention
from app.database import corrections, versions
from check_restart import lab
from test_corrections import correct, proposal
from test_imports import factory_for
from test_monitoring import DATA as DATASETS, create, finish as monitored, send
from test_recommendations import DATA, RULES
from test_reconciliation import finish
from test_retention import age
from test_sessions import SESSION, browser, db, isolated, settings


def picks(c, path, revision, *numbers):
    page = c.get(f"{path}/repairs?revision={revision}").raise_for_status().json()
    edits = [{k: row[k] for k in ("ordinal", "column", "value", "token")} for row in page["items"]
             if "token" in row and (not numbers or row["ordinal"] in numbers)]
    return dict(revision=revision, edits=edits)


def preview(c, path, data):
    view = c.post(path+"/repairs/preview", json=data).raise_for_status().json()
    return dict(json=data | {"preview_digest": view["preview_digest"]},
                headers={"Idempotency-Key": str(uuid4())}), view


def approve(c, path, request):
    return c.post(path+"/repairs/approve", **request).raise_for_status().json()


def undo(c, path, revision, target):
    request, _ = preview(c, path, dict(revision=revision, reverse=target))
    return approve(c, path, request)


def test_individual_revision_and_ownership(settings, db):
    with browser(settings, db) as c, browser(settings, db) as other:
        c.post(SESSION)
        other.post(SESSION)
        path = finish(c, db, DATA, RULES)
        root = path+"/repairs"
        data = picks(c, path, 1, 2)
        request, view = preview(c, path, data)
        assert view["items"][0]["outcome"] == "duplicate"
        assert c.get(path+"/corrections").json() == []
        assert other.post(root+"/approve", **request).status_code == 404
        assert other.get(root+"?revision=1").status_code == 404
        changed = dict(revision=1, edits=[data["edits"][0] | {"value": "Hyderabad"}])
        tampered = request["json"] | changed
        assert c.post(root+"/approve", json=tampered, headers=request["headers"]).status_code == 409
        altered, view = preview(c, path, changed)
        assert view["items"][0]["outcome"] == "conflict"
        assert approve(c, path, altered)["revision"] == 2
        assert c.post(root+"/approve", **request).status_code == 409
        assert c.post(root+"/preview", json=data | {"revision": 2}).status_code == 409
        assert c.get(root+"/history/2").json()[0]["method"] == "modified"
        assert other.get(root+"/history/2").status_code == 404
        assert undo(c, path, 2, 2)["revision"] == 3
        assert approve(c, path, altered)["revision"] == 2
        assert c.get(path+"/summary").json()["finding_count"] == 132
        assert c.get(path+"/corrections").json()[1]["reversed_by"] == 3


def test_batch_interactions_and_history(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db, DATA, RULES)
        export = path+"/export?kind=reconciliation"
        original = c.get(export).raise_for_status().json()
        data = picks(c, path, 1)
        assert len(data["edits"]) == 129
        data["edits"].reverse()
        req, view = preview(c, path, data)
        assert view["after"] == dict(accepted=127, duplicate=2, conflict=1, invalid=3, findings=3)
        assert view["items"][-121]["related_ordinal"] == 12
        assert approve(c, path, req)["count"] == 129
        assert c.get(path+"/corrections").json()[0]["count"] == 129
        assert len(c.get(path+"/repairs/history/2").json()) == 129
        saved = c.get(export).raise_for_status().json()
        assert saved != original
        assert undo(c, path, 2, 2)["count"] == 129
        assert c.get(export+"&revision=2").json() == saved
        assert c.get(export+"&revision=1").json() == original
        assert c.get(path+"/summary").json()["invalid"] == 132
        assert c.get(path+"/results/12").json()["outcome"] == "invalid"
        # A former acceptance is no longer a live anchor.
        _, fresh = preview(c, path, picks(c, path, 3, 13))
        assert fresh["items"][0]["outcome"] == "accepted"


@pytest.mark.parametrize("anchor,dependent", [(12, 13), (13, 12)])
def test_dependent_duplicate_blocks_reversal(settings, db, anchor, dependent):
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db, DATA, RULES)
        for rev, n in [(1, anchor), (2, dependent)]:
            req, view = preview(c, path, picks(c, path, rev, n))
            row = view["items"][0]
            if rev == 1:
                assert row["outcome"] == "accepted"
            else:
                assert (row["outcome"], row["related_ordinal"], row["related_valid_from"]) == ("duplicate", anchor, 2)
            approve(c, path, req)
        url = path+"/repairs/preview"
        blocked = c.post(url, json=dict(revision=3, reverse=2))
        assert blocked.status_code == 409 and f"#{dependent}" in blocked.text
        assert c.get(path).json()["revision"] == 3
        assert undo(c, path, 3, 3)["revision"] == 4
        assert undo(c, path, 4, 2)["revision"] == 5
        for n in (2, 4):
            assert c.post(url, json=dict(revision=5, reverse=n)).status_code == 409


def test_manual_intervening_edit_and_expiry(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db, DATA, RULES)
        correct(c, path, proposal(10, 2, "-2"))
        correct(c, path, proposal(10, 2, "15", 2))
        blocked = c.post(path+"/repairs/preview", json=dict(revision=3, reverse=2))
        assert blocked.status_code == 409 and "later edit" in blocked.text
        req, _ = preview(c, path, dict(revision=3, reverse=3))
        assert approve(c, path, req) == approve(c, path, req)
        assert c.get(path+"/results/10").json()["fields"][2] == "-2"
        age(db)
        assert c.post(path+"/repairs/approve", **req).status_code == 401
        db.exec_driver_sql("SET CONSTRAINTS ALL IMMEDIATE")
        assert retention.reclaim_one(db) == (1, 1)
        assert not db.scalar(sa.select(sa.func.count()).select_from(corrections))


def test_monitored_json_with_running_analysis(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        ds = create(c)
        raw = (b'[{"order_id":"J","city":"Chennaii","amount":12.45,"ordered":"2026-04-18",'
               b'"region":null,"verified_region":"North"}]')
        path = monitored(c, db, send(c, ds, raw, api=True).json()["id"], RULES)
        def sample():
            return c.get(DATASETS+"/"+ds).raise_for_status().json()["items"][0]
        source = sample()["current"]
        url = path+"/analysis?revision=1"
        c.post(url).raise_for_status()
        job = analysis.claim(factory_for(db))
        for rev in (1, 2):
            approve(c, path, preview(c, path, picks(c, path, rev))[0])
        assert not analysis.publish(factory_for(db), job, {"flagged": 1})
        assert c.get(url).json()["status"] == "cancelled"
        assert sample()["source"] == source and sample()["current"]["accepted"] == 1
        undo(c, path, 3, 3)
        result = c.get(path+"/results/1").json()
        assert result["fields"][1] == "Chennai" and result["value_types"][4] == "null"
        assert sample()["source"] == source and sample()["current"]["invalid"] == 1


def test_receipt_guard_rollback_and_bounds(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db, DATA, RULES)
        data = picks(c, path, 1, 2, 3)
        req, _ = preview(c, path, data)
        for edits, status in [([], 422), (data["edits"]*101, 422),
                              ([data["edits"][0] | {"ordinal": 1}], 409),
                              ([data["edits"][0] | {"token": "0"*64}], 409)]:
            assert c.post(path+"/repairs/preview", json=dict(revision=1, edits=edits)).status_code == status
        db.exec_driver_sql("ALTER TABLE jobs ADD CONSTRAINT stop_revision CHECK (revision=1)")
        assert c.post(path+"/repairs/approve", **req).status_code == 500
        assert not db.scalar(sa.select(sa.func.count()).select_from(corrections))
        assert db.scalar(sa.select(sa.func.count()).select_from(versions)) == 133
        db.exec_driver_sql("ALTER TABLE jobs DROP CONSTRAINT stop_revision")
        assert approve(c, path, req)["count"] == 2
        receipt = db.execute(sa.select(corrections)).mappings().one()
        for manifest, target in [({"2": [2, "reversal"]}, 2), ({"1": [1, "manual"], "3": [2, "manual"]}, None)]:
            with pytest.raises(sa.exc.IntegrityError), db.begin_nested():
                db.execute(corrections.insert().values(
                    import_id=receipt.import_id, workspace_id=receipt.workspace_id, request_key=uuid4(),
                    request_digest="1"*64, revision=3, ordinal=int(next(iter(manifest))),
                    previous_from=2 if target else 1, members=manifest, reverses=target, previous_stats={}))


@pytest.mark.parametrize("same", [True, False])
def test_racing_batches(settings, same):
    with lab() as (engine, _), browser(settings, engine) as c:
        c.post(SESSION)
        path = finish(c, engine, DATA, RULES)
        first = preview(c, path, picks(c, path, 1, 2, 3))[0]
        second = first if same else preview(c, path, picks(c, path, 1, 3, 4))[0]
        barrier = Barrier(2)
        def apply(req):
            barrier.wait(timeout=10)
            return c.post(path+"/repairs/approve", **req).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(apply, [first, second])) == [200, 200 if same else 409]
        assert c.get(path).json()["revision"] == 2
        assert len(c.get(path+"/corrections").json()) == 1


def test_page_boundary_and_revision_fence(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        raw = DATA.splitlines()[0] + b"\n" + b"".join(
            f"T{i},chennai,15.00,2026-04-18,North,North\n".encode() for i in range(201))
        path = finish(c, db, raw, RULES)
        url = path+"/repairs?revision=1"
        first = picks(c, path, 1)
        second = c.get(url+"&offset=200").raise_for_status().json()
        assert second["total"] == 201 and len(second["items"]) == 1
        last = {k: second["items"][0][k] for k in first["edits"][0]}
        assert last["ordinal"] == 201 and len(first["edits"]) == 200
        too_many = dict(revision=1, edits=first["edits"]+[last])
        assert c.post(path+"/repairs/preview", json=too_many).status_code == 422
        assert approve(c, path, preview(c, path, first)[0])["count"] == 200
        assert c.get(url).status_code == 409
        assert c.post(path+"/repairs/preview", json=dict(revision=2, edits=[last])).status_code == 409
        assert c.get(path+"/summary").json()["accepted"] == 200


def test_measured_order_group(settings):
    with lab() as (engine, _), browser(settings, engine) as c:
        c.post(SESSION)
        path = finish(c, engine, DATA, RULES)
        marks = [perf_counter()]
        selected = picks(c, path, 1, *range(14, 134))
        marks.append(perf_counter())
        req, view = preview(c, path, selected)
        marks.append(perf_counter())
        assert approve(c, path, req)["count"] == 120
        marks.append(perf_counter())
        reverse, restored = preview(c, path, dict(revision=2, reverse=2))
        marks.append(perf_counter())
        assert approve(c, path, reverse)["count"] == 120
        marks.append(perf_counter())
        assert view["after"] == dict(accepted=121, duplicate=0, conflict=0, invalid=12, findings=12)
        assert restored["after"] == view["before"]
        assert c.get(path+"/summary").json()["finding_count"] == 132
        print("Synthetic 120-row group, ms", [round((b-a)*1000, 1) for a, b in zip(marks, marks[1:])])
