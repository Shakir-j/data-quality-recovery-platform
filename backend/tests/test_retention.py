from datetime import timedelta
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app import analysis, retention, worker
from app.csv_input import spreadsheet_cell
from app.database import (analysis as reports, chunks, jobs, metadata, workspaces)
from check_restart import lab
from test_corrections import correct, proposal
from test_imports import factory_for
from test_reconciliation import finish, create, DEMO, policy
from test_sessions import SESSION, browser, db, isolated, settings


def test_upgrade_with_published_revision(settings, isolated):
    from alembic import command
    from alembic.config import Config
    cfg = Config("alembic.ini")
    cfg.attributes["connection"] = isolated
    command.upgrade(cfg, "0006_analysis")
    with browser(settings, isolated) as c:
        c.post(SESSION)
        path = finish(c, isolated)
        correct(c, path, proposal(5, 2, "15"))
        isolated.exec_driver_sql("SET CONSTRAINTS ALL IMMEDIATE")
        url = path+"/export?kind=reconciliation"
        before = c.get(url).raise_for_status().content
        command.upgrade(cfg, "head")
        assert c.get(url).raise_for_status().content == before
        assert retention.reclaim_one(isolated) is None
        with pytest.raises(sa.exc.DBAPIError), isolated.begin_nested():
            isolated.execute(chunks.delete())


def age(conn, hours=25):
    expiry = sa.func.now() - timedelta(hours=hours)
    conn.execute(workspaces.update().values(created_at=expiry-timedelta(days=1), expires_at=expiry))


def test_grace_graph_atomicity_and_repeat(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        path = finish(c, db)
        c.post(path+"/analysis?revision=1").raise_for_status()
        assert analysis.run_once(factory_for(db))
        correct(c, path, proposal(5, 2, "15"))
        dataset = c.post("/api/v1/datasets", json={"name": "Retention"}).raise_for_status().json()["id"]
        c.post("/api/v1/templates", json=dict(format="rules-v1", name="Orders", version=1,
                                             config=policy(0))).raise_for_status()
        response = c.post("/api/v1/imports", params=dict(dataset_id=dataset, filename="orders.csv"), content=DEMO,
                          headers={"Content-Type": "text/csv", "Idempotency-Key": str(uuid4())}).raise_for_status()
        path = "/api/v1/imports/" + response.json()["id"]
        saved = c.put(path+"/schema", json=dict(config=policy(0), config_digest=None)).raise_for_status()
        c.post(path+"/start", params=dict(config_digest=saved.json()["config_digest"])).raise_for_status()
        assert worker.run_once(factory_for(db))
        assert c.get(path).json()["status"] == "completed"
        db.exec_driver_sql("SET CONSTRAINTS ALL IMMEDIATE")
        assert all(db.scalar(sa.select(sa.func.count()).select_from(t)) for t in metadata.tables.values())
        assert retention.reclaim_one(db) is None
        c.delete(SESSION).raise_for_status()
        age(db, 23)
        assert retention.reclaim_one(db) is None
        age(db)
        assert retention.plan(db) == dict(eligible=1, imports=2)
        with pytest.raises(sa.exc.DBAPIError), db.begin_nested():
            db.execute(chunks.delete())
        with db.begin_nested() as batch:
            assert retention.reclaim_one(db) == (1, 0)
            batch.rollback()
        assert retention.plan(db)["imports"] == 2
        assert retention.reclaim_one(db) == (1, 0)
        assert retention.reclaim_one(db) == (1, 1)
        assert retention.reclaim_one(db) is None
        assert not any(db.scalar(sa.select(sa.func.count()).select_from(t)) for t in metadata.tables.values())


@pytest.mark.parametrize("analytical", [True, False])
def test_abandoned_only_after_inactivity(settings, db, analytical):
    factory = factory_for(db)
    with browser(settings, db) as c:
        c.post(SESSION)
        if analytical:
            path = finish(c, db)
            c.post(path+"/analysis?revision=1").raise_for_status()
            table, claim = reports, analysis.claim
        else:
            path = create(c, DEMO, policy(0))
            table, claim = jobs, worker.claim
        job = claim(factory)
        age(db)
        assert retention.reclaim_one(db) is None
        assert c.get(path+"/export").status_code == 401
        db.execute(table.update().values(updated_at=sa.func.now()-timedelta(days=2)))
        assert retention.reclaim_one(db) == (1, 1)
        if analytical:
            assert not analysis.publish(factory, job, {"flagged": 0})
        else:
            assert not worker.renew(factory, job, 0)


def test_skip_busy_and_commit_isolation(settings):
    with lab() as (engine, _):
        with engine.begin() as conn, browser(settings, conn) as c:
            c.post(SESSION)
            age(conn)
        with engine.begin() as first, engine.begin() as second:
            first.execute(sa.select(workspaces).with_for_update(read=True, key_share=True))
            assert retention.reclaim_one(second) is None
        with engine.begin() as conn:
            assert retention.reclaim_one(conn) == (0, 1)
        with engine.begin() as conn:
            assert retention.reclaim_one(conn) is None


def test_request_safety_and_export_backpressure(settings, db):
    with browser(settings, db) as c:
        assert c.post(SESSION, headers=[("Origin", settings.origin), ("Origin", "null")]).status_code == 403
        c.post(SESSION).raise_for_status()
        path = finish(c, db)
        for send, suffix in [(c.put, "/schema"), (c.post, "/corrections/preview")]:
            bad = send(path+suffix, json={"private": "sensitive"}, headers={"Content-Encoding": "gzip"})
            assert bad.status_code == 415 and "sensitive" not in bad.text
            assert bad.headers["x-content-type-options"] == "nosniff"
            large = send(path+suffix, content=b" "*131073, headers={"Content-Type": "application/json"})
            assert large.status_code == 413 and "128 KiB" in large.text
        slots = c.app.state.exports
        for _ in range(2):
            c.portal.call(slots.acquire)
        assert c.get(path+"/export").status_code == 503
        slots.release()
        assert c.get(path+"/export").status_code == 200
        assert spreadsheet_cell("\u2060 =1") == "'\u2060 =1"


@pytest.mark.parametrize("origin", ["https://:pw@example.test", "https://example.test:0",
                                    "https://*.test", "https://bad host"])
def test_invalid_origins(monkeypatch, origin):
    from app.config import Settings
    monkeypatch.setenv("DQP_MODE", "production")
    monkeypatch.setenv("DQP_ORIGIN", origin)
    with pytest.raises(ValueError):
        Settings.load()
