"""Production safeguards using only the existing disposable PostgreSQL fixtures."""
from contextlib import nullcontext
from dataclasses import replace
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

from app import analysis, hosted, operations, worker
from app.config import Settings
from app.database import workspaces
from test_imports import factory_for
from test_reconciliation import DEMO, policy
from test_schema_api import create
from test_sessions import LIVE, READY, SESSION, browser, settings, isolated, db


def test_only_public_production_health_gets_are_readable_from_pages(settings, db):
    origin = "https://shakir-j.github.io"
    web = replace(settings, origin="https://review.invalid", production=True)
    with browser(web, db) as c:
        for path, status in [(LIVE, "live"), (READY, "ready")]:
            result = c.get(path, headers={"Origin": origin})
            assert result.status_code == 200 and result.json() == {"status": status}
            assert result.headers["access-control-allow-origin"] == origin
            assert "Origin" in result.headers["vary"] and result.headers["cache-control"] == "no-store"
            assert "access-control-allow-credentials" not in result.headers
            assert "set-cookie" not in result.headers
            for other in [origin + ".invalid", "null", "http://shakir-j.github.io", web.origin]:
                assert "access-control-allow-origin" not in c.get(path, headers={"Origin": other}).headers
            assert "access-control-allow-origin" not in c.options(path, headers={"Origin": origin}).headers
            assert c.post(path, headers={"Origin": origin}).status_code == 403
        assert c.post(SESSION, headers={"Origin": origin}).status_code == 403
        assert "secure" in c.post(SESSION).headers["set-cookie"].lower()
        assert "access-control-allow-origin" not in c.get(SESSION, headers={"Origin": origin}).headers
        assert "access-control-allow-origin" not in c.get(LIVE + "/extra", headers={"Origin": origin}).headers
    with browser(settings, db) as c:
        assert "access-control-allow-origin" not in c.get(LIVE, headers={"Origin": origin}).headers


def test_release_fails_closed_until_schema_is_current(isolated, settings, monkeypatch):
    from app import release
    from test_sessions import upgrade

    # Use the existing disposable connection while exercising the actual startup verifier.
    engine = SimpleNamespace(begin=lambda: nullcontext(isolated), dispose=lambda: None)
    monkeypatch.setattr(release, "make_engine", lambda _: engine)
    monkeypatch.setattr(release.Settings, "load", lambda: replace(settings, production=True))
    monkeypatch.setattr(release.sys, "argv", ["release"])
    started = []
    monkeypatch.setattr(release.uvicorn, "run", lambda app, **_: started.append(app))
    with pytest.raises(SystemExit, match="Startup check failed"):
        release.main()
    assert not started
    upgrade(isolated)
    release.main()
    assert started == ["app.main:app"]


def test_hosted_database_requires_verified_tls(monkeypatch):
    monkeypatch.setenv("DQP_MODE", "production")
    monkeypatch.setenv("DQP_ORIGIN", "https://review.invalid")
    monkeypatch.setenv("DQP_DB_HOST", "demo.invalid")
    monkeypatch.delenv("PGSSLROOTCERT", raising=False)
    assert Settings.load().database.query == {"sslrootcert": "system", "sslmode": "verify-full"}
    for name in ("demo-pooler.invalid", "/tmp", "demo.invalid,other.invalid"):
        monkeypatch.setenv("DQP_DB_HOST", name)
        with pytest.raises(ValueError):
            Settings.load()


def test_analysis_grace_expires_and_never_masks_dead_thread(monkeypatch):
    runner = hosted.Runner(None)
    assert runner.status().worker == "unavailable" and not runner.healthy()
    monkeypatch.setattr(runner.thread, "is_alive", lambda: True)
    monkeypatch.setattr(hosted, "time", SimpleNamespace(monotonic=lambda: 100))
    runner.progress = (75, False)
    assert runner.status().worker == "stale"
    runner.progress = (75, True)
    assert runner.status().worker == "busy"
    runner.progress = (9, True)
    assert runner.status().worker == "stale"
    runner.progress = (-21, True)
    assert not runner.healthy()
    runner.pulse()
    assert runner.healthy() and runner.status().worker == "recent"
    runner.stop.set()
    assert runner.status().worker == "unavailable" and not runner.healthy()
    with pytest.raises(hosted.Shutdown):
        runner.pulse()


def test_queue_wakes_on_commit_and_waits_for_outstanding_leases(settings, db):
    factory = factory_for(db)
    runner = hosted.Runner(factory)
    with browser(settings, db) as c:
        c.app.state.runner = runner
        with factory() as session:
            session.begin()
            operations.notify_on_commit(SimpleNamespace(app=c.app), session)
            session.rollback()
        assert not runner.wake.is_set() and not hosted.pending(factory)
        c.post(SESSION).raise_for_status()
        path = create(c, DEMO, policy(0))
        assert runner.wake.is_set() and hosted.pending(factory)
        runner.wake.clear()
        assert worker.run_once(factory)
        assert not hosted.pending(factory)
        c.post(path+"/analysis?revision=1").raise_for_status()
        assert runner.wake.is_set()
        job = analysis.claim(factory)
        assert job and hosted.pending(factory)
        assert analysis.publish(factory, job, {"flagged": 0})
        assert not hosted.pending(factory)


def test_hosted_creation_budget_preserves_existing_sessions(settings, db):
    web = replace(settings, origin="https://review.invalid", production=True)
    with browser(web, db) as c:
        for _ in range(20):
            c.cookies.clear()
            assert c.post(SESSION).status_code == 201
        assert c.post(SESSION).status_code == 200
        c.cookies.clear()
        assert c.post(SESSION).json()["error"]["code"] == "DEMO_BUSY"
        assert db.scalar(sa.select(sa.func.count()).select_from(workspaces)) == 20
