"""Workspace dashboard projection, worker evidence and bounded lookup."""
import sqlalchemy as sa
from app import operations, drift
from check_restart import lab
from test_imports import URL
from test_monitoring import create, send
from test_reconciliation import finish
from test_recommendations import DATA, RULES
from test_repairs import picks, approve, preview
from test_sessions import SESSION, browser, settings, isolated, db


def test_worker_signal_uses_server_session_and_expires(monkeypatch):
    assert operations.state(None) == "unavailable"
    assert operations.state(20) == "recent"
    assert operations.state(20.01) == operations.state(-1) == "stale"
    with lab() as (engine, name):
        monkeypatch.setattr(operations, "NAME", name[:60])
        with operations.heartbeat(engine) as tick:
            tick()
            with engine.connect() as conn:
                assert operations.status(conn).worker == "recent"
                assert conn.scalar(sa.text("select count(*) from pg_stat_activity where "
                                           "application_name=:name and xact_start is null"), {"name": operations.NAME}) == 1
            tick(analysing=True)
            monkeypatch.setattr(operations, "STALE", 0)
            with engine.connect() as conn:
                assert operations.status(conn).worker == "busy"
            tick(analysing=False)
            with engine.connect() as conn:
                assert operations.status(conn).worker == "stale"
        with engine.connect() as conn:
            assert operations.status(conn).worker == "unavailable"


def test_service_scope_and_revision_consistent_lookup(settings, db):
    with browser(settings, db) as c, browser(settings, db) as other:
        workspace = c.post(SESSION).json()["id"]
        other.post(SESSION)
        path = finish(c, db, DATA, RULES)
        endpoint = URL+"?service=true&workspace_id="+workspace
        assert other.get(endpoint).status_code == 412
        assert other.get(URL+"?service=true").json()["items"] == []
        report = c.get(endpoint).raise_for_status().json()
        assert set(report["service"]) == {"worker"}
        item = report["items"][0]
        assert item["completed_at"] and item["finding_count"] == 132
        url = path+"/repairs?revision=1&ordinal=133"
        assert other.get(url).status_code == 404
        result = c.get(url).raise_for_status().json()
        assert result["total"] == 1 and result["items"][0]["ordinal"] == 133
        assert c.get(url+"&offset=1").status_code == 422
        req, _ = preview(c, path, picks(c, path, 1, 133))
        assert approve(c, path, req)["revision"] == 2
        assert c.get(url).status_code == 409
        assert c.get(url.replace("revision=1", "revision=2")).json()["items"] == []
        new = c.get(endpoint).json()["items"][0]
        assert new["completed_at"] == item["completed_at"] and new["finding_count"] == 131


def test_compatible_template_is_available_without_applying(settings, db):
    with browser(settings, db) as c:
        c.post(SESSION)
        dataset = create(c)
        path = URL+"/"+send(c,dataset,DATA).json()["id"]
        assert c.get(path+"/schema").json()["compatible"] == []
        c.post("/api/v1/templates", json={"name":"Repairs","config":RULES,"version":1,"format":"rules-v1"}).raise_for_status()
        draft = c.get(path+"/schema").json()
        assert draft["dataset_name"] == "Orders" and draft["config"] is None
        assert draft["compatible"][0]["label"] == "Repairs · v1"
        saved = c.put(path+"/schema", json={"config_digest":None,"config":RULES}).raise_for_status().json()
        assert draft["compatible"][0]["digest"] == saved["config_digest"]
        assert c.get(path).json()["status"] == "preview"
        assert drift.category_count({"A":1}) == "1 category"
        assert drift.category_count({"A":1,"B":1}) == "2 categories"
