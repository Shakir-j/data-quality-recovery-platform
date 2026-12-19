"""Worker faults are injected in test scopes only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import psycopg
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app import worker
from app.database import findings, jobs, versions
from app.job_state import RETRY_DELAYS
from check_restart import lab, submit
from test_imports import factory_for
from test_reconciliation import DEMO, policy
from test_schema_api import create
from test_sessions import SESSION, browser, db, isolated, settings


def age(conn, seconds=60):
    conn.execute(jobs.update().values(updated_at=sa.func.clock_timestamp()-timedelta(seconds=seconds)))


def test_claim_race_and_late_writes(settings):
    with lab() as (engine, _), browser(settings, engine) as client:
        client.post(SESSION)
        path = submit(client)
        factory = sessionmaker(engine)
        old = worker.claim(factory)
        history = "/api/v1/imports?recovery_only=true"
        assert client.get(history).json()["total"] == 0
        with engine.begin() as conn:
            age(conn)
        assert not worker.renew(factory, old, 0)
        assert not worker.stop_attempt(factory, old, 0, "Expired")
        assert client.get(path).json()["status"] == "interrupted"
        assert client.get(history).json()["total"] == 1
        with browser(settings, engine) as other:
            other.post(SESSION)
            assert other.get(history).json()["total"] == 0
            assert other.get(path).status_code == 404

        def race():
            barrier.wait(timeout=10)
            return worker.claim(factory)

        # Independent connections start together. Exactly one generation wins.
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = list(pool.map(lambda _: race(), range(2)))
        winner, = [x for x in attempts if x]
        assert winner.attempt == 2
        assert not worker.renew(factory, old, 0)
        assert not worker.stop_attempt(factory, old, 0, "Obsolete")
        assert not worker.publish(factory, old, 0, [], False)
        worker.process(factory, winner)
        assert not worker.stop_attempt(factory, winner, 0, "Too late")
        assert not worker.stop_attempt(factory, old, 0, "Too late")
        assert not worker.publish(factory, old, 0, [], False)
        assert client.get(path).json()["status"] == "completed"
        assert client.get(history).json()["items"][0]["attempt"] == 2
        assert worker.claim(factory) is None
        with engine.connect() as conn:
            assert conn.scalar(sa.select(sa.func.count()).select_from(jobs)) == 1
            assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 1000


@pytest.mark.parametrize("checkpoint", [250, 1000])
def test_lost_ack_after_real_commit(settings, monkeypatch, checkpoint):
    with lab() as (engine, _), browser(settings, engine) as client:
        client.post(SESSION)
        path = submit(client)
        commit = engine.dialect.do_commit
        lost = []

        def lose_ack(connection):
            with connection.cursor() as cursor:
                cursor.execute("SELECT checkpoint FROM jobs")
                value = cursor.fetchone()[0]
            commit(connection)
            if not lost and value == checkpoint:
                lost.append(value)
                raise psycopg.OperationalError("simulated acknowledgement loss")

        with monkeypatch.context() as patch:
            patch.setattr(engine.dialect, "do_commit", lose_ack)
            assert worker.run_once(sessionmaker(engine))
        assert lost == [checkpoint]
        item = client.get(path).json()
        assert item["status"] == "completed" and item["attempt"] == 1
        assert item["checkpoint"] == 1000
        assert client.get(path + "/summary").json()["finding_count"] == 300
        with engine.connect() as conn:
            assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 1000


def test_connection_loss_before_final_commit(settings):
    with lab() as (engine, _), browser(settings, engine) as client:
        client.post(SESSION)
        path = submit(client)
        factory = sessionmaker(engine)
        writes = []

        def disconnect(conn, cursor, statement, parameters, context, many):
            if context.isinsert and context.compiled.statement.table.name == versions.name:
                writes.append(True)
                if len(writes) == 4:
                    # The INSERT ran. Close only the test connection before its commit.
                    conn.connection.driver_connection.close()

        sa.event.listen(engine, "after_cursor_execute", disconnect)
        try:
            assert worker.run_once(factory)
        finally:
            sa.event.remove(engine, "after_cursor_execute", disconnect)
        assert len(writes) == 4
        item = client.get(path).json()
        assert item["status"] == "interrupted" and item["checkpoint"] == 750
        assert item["error"] is None
        for kind in ("accepted", "duplicate", "conflict", "invalid", "findings", "reconciliation"):
            assert client.get(path + "/export?kind=" + kind).status_code == 409
        with engine.begin() as conn:
            assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 750
            assert conn.scalar(sa.select(sa.func.count()).select_from(findings)) == 200
            age(conn)
        assert worker.run_once(factory)
        assert client.get(path).json()["attempt"] == 2
        assert client.get(path + "/summary").json()["accepted"] == 400


def test_backoff_and_exhaustion(settings, db, monkeypatch):
    factory = factory_for(db)

    def unavailable(*args):
        raise sa.exc.TimeoutError("private diagnostics")

    monkeypatch.setattr(worker, "prepare", unavailable)
    with browser(settings, db) as client:
        client.post(SESSION)
        path = create(client, DEMO, policy(0))
        for attempt, seconds in enumerate(RETRY_DELAYS, 1):
            assert worker.run_once(factory)
            item = client.get(path).json()
            assert item["status"] == "interrupted" and item["attempt"] == attempt
            assert not item["error"] and item["checkpoint"] == 0
            age(db, seconds - 1)
            assert worker.claim(factory) is None
            age(db, seconds + 1)
        assert worker.run_once(factory)
        item = client.get(path).json()
        assert item["status"] == "failed" and item["attempt"] == 5
        assert "Retry limit" in item["error"]
        age(db)
        assert not worker.run_once(factory)
        assert client.get(path + "/export").status_code == 409


def test_commit_and_inspection_both_lose_connection(settings, db, monkeypatch):
    factory = factory_for(db)
    publish = worker.publish

    def uncertain(*args):
        assert publish(*args)
        raise ConnectionError()

    def offline(*args):
        raise ConnectionError()

    with browser(settings, db) as client:
        client.post(SESSION)
        path = submit(client)
        with monkeypatch.context() as patch:
            patch.setattr(worker, "publish", uncertain)
            patch.setattr(worker, "committed", offline)
            assert worker.run_once(factory)
        # The last confirmed checkpoint was zero. An error handler must not undo 250.
        item = client.get(path).json()
        assert item["status"] == "running" and item["checkpoint"] == 250
        age(db)
        assert worker.run_once(factory)
        assert client.get(path).json()["attempt"] == 2
        assert client.get(path + "/summary").json()["finding_count"] == 300


def test_retry_classification():
    for error in (psycopg.errors.SerializationFailure, psycopg.errors.DeadlockDetected,
                  psycopg.errors.LockNotAvailable, psycopg.errors.QueryCanceled):
        assert worker.transient(sa.exc.OperationalError(None, None, error()))
    assert not worker.transient(sa.exc.OperationalError(None, None, psycopg.errors.InvalidPassword()))
    assert not worker.transient(ValueError("permanent"))


@pytest.mark.parametrize("fault", ["source", "schema", "prefix", "findings", "permanent"])
def test_permanent_recovery_failure(settings, db, monkeypatch, fault):
    factory = factory_for(db)
    with browser(settings, db) as client:
        client.post(SESSION)
        path = submit(client)
        first = worker.claim(factory)

        def interrupt(n):
            if n == 500:
                raise InterruptedError

        with pytest.raises(InterruptedError):
            worker.process(factory, first, after_commit=interrupt)
        age(db)
        if fault == "source":
            monkeypatch.setattr(worker, "digest", lambda data: "incorrect")
        elif fault == "schema":
            monkeypatch.setattr(worker.Schema, "fingerprint", lambda self: "incorrect")
        elif fault == "prefix":
            db.execute(versions.delete().where(versions.c.ordinal == 500))
        elif fault == "findings":
            db.execute(findings.delete().where(findings.c.ordinal == 253))
        else:
            def permanent(*args):
                raise sa.exc.IntegrityError("private diagnostics", {}, ValueError())
            monkeypatch.setattr(worker, "prepare", permanent)
        assert worker.run_once(factory)
        item = client.get(path).json()
        assert item["status"] == "failed" and item["checkpoint"] == 500 and item["attempt"] == 2
        assert "private" not in item["error"]
        assert not worker.stop_attempt(factory, first, 500, "Stale")
        assert client.get(path).json()["error"] == item["error"]
        assert not worker.run_once(factory)
        for suffix in ("/summary", "/results", "/export?kind=reconciliation"):
            assert client.get(path + suffix).status_code == 409


def test_renewal_and_revoked_failure(settings, db, monkeypatch):
    factory = factory_for(db)
    with browser(settings, db) as client:
        client.post(SESSION)
        path = create(client, DEMO, policy(0))
        first = worker.claim(factory)
        age(db, 10)
        before = db.scalar(sa.select(jobs.c.updated_at))
        assert worker.renew(factory, first, 0)
        assert db.scalar(sa.select(jobs.c.updated_at)) > before
        assert not worker.renew(factory, first, 1)
        assert worker.claim(factory) is None
        monkeypatch.setattr(worker, "RENEW_AFTER", 0)
        worker.process(factory, first)
        assert client.get(path).json()["status"] == "completed"
        create(client, DEMO, policy(0))
        other = worker.claim(factory)
        assert client.delete(SESSION).status_code == 204
        assert not worker.renew(factory, other, 0)
        assert not worker.stop_attempt(factory, other, 0, "Must not publish")
        assert not worker.publish(factory, other, 0, [], False)
        assert db.scalar(sa.select(jobs.c.status).where(jobs.c.import_id == other.import_id)) == "running"
