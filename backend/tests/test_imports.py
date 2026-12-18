import asyncio
import csv
from datetime import timedelta
from io import StringIO
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app.csv_input import CHUNK, GROUP, digest
from app.database import chunks, imports, jobs, receipts, versions, workspaces
from app.worker import claim, prepare, process, publish
from test_sessions import SESSION, browser, db, isolated, settings

URL = "/api/v1/imports"
CSV = b'\xef\xbb\xbfid,description\r\n001,"x,y"\r\n002,"line\r\nbreak"\r\n003,\r\n004\r\n005,=2+2\r\n'


@pytest.fixture(autouse=True)
def legacy_uploads(monkeypatch):
    # Recreate the immutable settings of pre-migration drafts for the original regression suite.
    from app import imports as routes
    from app.csv_input import SETTINGS
    monkeypatch.setattr(routes, "UPLOAD_SETTINGS", SETTINGS)


def upload(client, data=CSV, key=None, name="test.csv"):
    return client.post(URL, params={"filename": name}, content=data, headers={
        "Content-Type": "text/csv", "Idempotency-Key": str(key or uuid4())})


def factory_for(conn):
    return sessionmaker(bind=conn, join_transaction_mode="create_savepoint")


def test_replay_before_parsing(settings, db, monkeypatch):
    with browser(settings, db) as client:
        client.post(SESSION)
        key = uuid4()
        draft = upload(client, key=key)
        assert draft.status_code == 201
        assert upload(client, b'"unfinished', key).status_code == 409
        monkeypatch.setattr("app.imports.inspect_csv", lambda data: pytest.fail("parsed a retry"))
        retry = upload(client, key=key)
        assert retry.status_code == 200 and retry.json() == draft.json()


def test_expiry_during_publication(settings, db):
    factory = factory_for(db)
    with browser(settings, db) as client:
        client.post(SESSION)
        path = URL + "/" + upload(client).json()["id"]
        client.post(path + "/start")
        job = claim(factory)

        # Simulate the clock crossing expiry after the initial lock, without sleeping.
        def expire(conn, cursor, statement, parameters, context, many):
            if context.isinsert and context.compiled.statement.table.name == versions.name:
                conn.execute(workspaces.update().where(workspaces.c.id == job.workspace_id).values(
                    created_at=sa.func.now() - timedelta(days=2),
                    expires_at=sa.func.now() - timedelta(days=1)))

        sa.event.listen(db, "after_cursor_execute", expire)
        try:
            process(factory, job)
        finally:
            sa.event.remove(db, "after_cursor_execute", expire)
        assert db.scalar(sa.select(sa.func.count()).select_from(versions)) == 0
        assert db.execute(sa.select(jobs.c.checkpoint, jobs.c.processed, jobs.c.rejected)).one() == (0, 0, 0)


def test_orders_sample(settings, db):
    sample = Path(__file__).resolve().parents[2] / "data" / "samples" / "orders-100.csv"
    raw = sample.read_bytes()
    header, *expected = csv.reader(StringIO(raw.decode("utf-8"), newline=""))
    factory = factory_for(db)
    with browser(settings, db) as client:
        client.post(SESSION)
        draft = upload(client, raw, name=sample.name).json()
        assert draft["columns"] == header and len(header) == 8
        assert draft["total"] == len(expected) == 100
        assert draft["preview"] == expected[:8] and draft["preview"][0][0] == "000001"
        path = URL + "/" + draft["id"]
        assert client.post(path + "/start").status_code == 202
        process(factory, claim(factory))
        item = client.get(URL).json()["items"][0]
        assert item["id"] == draft["id"] and item["status"] == "completed"
        assert item["processed"] == 100 and item["rejected"] == 0
        rows = []
        for offset in range(0, 100, 20):
            page = client.get(path + "/results", params={"offset": offset, "limit": 20}).json()
            assert page["total"] == 100 and len(page["items"]) == 20
            rows.extend(page["items"])
        assert [row["ordinal"] for row in rows] == list(range(1, 101))
        assert [row["fields"] for row in rows] == expected
        assert b"".join(db.scalars(sa.select(chunks.c.payload).order_by(chunks.c.sequence))) == raw
        export = client.get(path + "/export")
        assert export.status_code == 200 and "attachment" in export.headers["content-disposition"]
        assert list(csv.reader(StringIO(export.text, newline=""))) == [header, *expected]


def test_roundtrip(settings, db):
    factory = factory_for(db)
    with browser(settings, db) as client:
        assert upload(client).status_code == 401
        client.post(SESSION)
        key = uuid4()
        draft = upload(client, key=key)
        assert draft.status_code == 201, draft.text
        item = draft.json()
        assert item["status"] == "preview" and item["fingerprint"] == digest(CSV)
        assert item["preview"][1] == ["002", "line\r\nbreak"]
        assert db.scalar(sa.select(chunks.c.payload)) == CSV
        assert upload(client, key=key).json() == item
        assert upload(client, CSV + b"6,other", key).status_code == 409
        assert upload(client, key=key, name="new.csv").status_code == 409
        other = upload(client).json()
        assert other["id"] != item["id"]
        path = URL + "/" + item["id"]
        # PostgreSQL now() is shared by both drafts in the outer test transaction.
        # For ties the history order must use descending UUID on every page.
        assert other["created_at"] == item["created_at"]
        pages = [client.get(URL, params={"limit": 1, "offset": i}).json() for i in (0, 1)]
        assert [page["items"][0]["id"] for page in pages] == sorted(
            [item["id"], other["id"]], reverse=True)
        assert all(page["total"] == 2 for page in pages)
        assert client.get(path + "/export").status_code == 409
        assert claim(factory) is None
        for _ in range(2):
            assert client.post(path + "/start").json()["status"] == "queued"
        job = claim(factory)
        assert job and claim(factory) is None
        process(factory, job)
        result = client.post(path + "/start").json()
        assert result["status"] == "completed" and result["checkpoint"] == result["total"] == 5
        assert result["processed"] == 4 and result["rejected"] == 1
        assert db.scalar(sa.select(sa.func.count()).select_from(jobs)) == 1
        assert client.get(path + "/results").json()["items"][2]["empty_cells"] == 1
        issue = client.get(path + "/results?rejected_only=true").json()
        assert issue["items"] == [{"ordinal": 4, "outcome": "wrong_width", "fields": ["004"],
                                   "empty_cells": 0}] and issue["total"] == 1
        export = client.get(path + "/export")
        assert export.status_code == 200 and "attachment" in export.headers["content-disposition"]
        assert export.content == (b'"id","description"\r\n"001","x,y"\r\n"002","line\r\nbreak"\r\n'
                                  b'"003",""\r\n"005","\'=2+2"\r\n')


def test_stale_tab_cannot_use_replacement_workspace(settings, db):
    with browser(settings, db) as client:
        previous = client.post(SESSION).json()["id"]
        assert client.delete(SESSION).status_code == 204
        current = client.post(SESSION).json()["id"]
        stale = {"workspace_id": previous}
        assert client.get(URL, params=stale).status_code == 412
        assert client.post(URL, params={**stale, "filename": "stale.csv"}, content=CSV,
                           headers={"Content-Type": "text/csv", "Idempotency-Key": str(uuid4())}
                           ).status_code == 412
        assert client.delete(SESSION, params=stale).status_code == 412
        assert client.get(SESSION).json()["id"] == current
        assert client.get(URL, params={"workspace_id": current}).json()["total"] == 0


def test_ownership(settings, db):
    with browser(settings, db) as a, browser(settings, db) as b:
        a.post(SESSION)
        b.post(SESSION)
        item = upload(a).json()
        path = URL + "/" + item["id"]
        assert b.post(path + "/start").status_code == 404
        assert b.get(URL).json() == {"items": [], "total": 0}
        a.post(path + "/start")
        factory = factory_for(db)
        process(factory, claim(factory))
        for suffix in ("", "/results", "/export"):
            denied = b.get(path + suffix)
            assert denied.status_code == 404 and item["id"] not in denied.text
        a.delete(SESSION)
        assert a.get(path + "/export").status_code == 401


def test_busy_upload_can_retry_without_a_storage_error(settings, db):
    with browser(settings, db) as client:
        client.post(SESSION)
        client.app.state.uploads = asyncio.Semaphore(0)
        key = uuid4()
        response = upload(client, key=key)
        assert response.status_code == 503
        error = response.json()["error"]
        assert error["code"] == "UPLOAD_BUSY" and error["retryable"]
        assert client.get(URL).json()["total"] == 0
        client.app.state.uploads.release()
        assert upload(client, key=key).status_code == 201


def test_ingress_limits(settings, db):
    with browser(settings, db) as client:
        client.post(SESSION)
        for data in [b"", b"a\n\xff", b'a\n"broken', b"x\n"]:
            assert upload(client, data).json()["error"]["code"] == "INVALID_CSV"
        for name in ("../bad.csv", "test.txt", "a\n.csv"):
            assert upload(client, name=name).status_code == 422
        assert upload(client, b"x" * (4194304 + 1)).status_code == 413
        assert client.get(URL + "?limit=51").status_code == 422
        assert client.post(URL + "?filename=x.csv", content=CSV,
                           headers={"Idempotency-Key": str(uuid4())}).status_code == 415
        assert upload(client, key="bad").status_code == 422
        assert client.get(URL).json()["total"] == 0


def test_atomic_draft_and_immutable_bytes(settings, db):
    with browser(settings, db) as client:
        client.post(SESSION)
        db.exec_driver_sql("ALTER TABLE idempotency_keys ADD CONSTRAINT fail_test CHECK (false)")
        assert upload(client).status_code == 500
        for table in (chunks, imports, receipts):
            assert db.scalar(sa.select(sa.func.count()).select_from(table)) == 0
        db.exec_driver_sql("ALTER TABLE idempotency_keys DROP CONSTRAINT fail_test")
        data = b"id\n" + (b"0" * 100 + b"\n") * 3000
        assert upload(client, data).status_code == 201
        parts = list(db.scalars(sa.select(chunks.c.payload).order_by(chunks.c.sequence)))
        assert len(parts[0]) == CHUNK and b"".join(parts) == data
        for statement in (chunks.update().values(payload=b"x"), chunks.delete(),
                          imports.update().values(total=9)):
            with pytest.raises(sa.exc.DBAPIError), db.begin_nested():
                db.execute(statement)


def test_group_rollback_and_replay(settings, db):
    factory = factory_for(db)
    with browser(settings, db) as client:
        client.post(SESSION)
        path = URL + "/" + upload(client).json()["id"]
        client.post(path + "/start")
        job = claim(factory)
        db.exec_driver_sql("ALTER TABLE jobs ADD CONSTRAINT stop_commit CHECK (checkpoint=0)")
        with pytest.raises(sa.exc.IntegrityError):
            process(factory, job)
        assert db.scalar(sa.select(sa.func.count()).select_from(versions)) == 0
        assert client.get(path).json()["checkpoint"] == 0
        db.exec_driver_sql("ALTER TABLE jobs DROP CONSTRAINT stop_commit")
        process(factory, job)
        assert not publish(factory, job, 0, prepare([["1", "2"]], job, 0, 2), False)
        assert client.get(path).json()["processed"] == 4


def test_interrupted_vs_reference(settings, db):
    data = b"id,note\n" + b"".join(
        f'{i:05d},"line\n{i}"\n'.encode() if i % 17 else b"short\n" for i in range(603))
    factory = factory_for(db)

    def snapshot(job):
        return db.execute(sa.select(versions.c.ordinal, versions.c.fields, versions.c.outcome,
                                    versions.c.empty_cells).where(versions.c.import_id == job.import_id)
                          .order_by(versions.c.ordinal)).all()

    def stop(offset):
        assert offset == GROUP
        raise InterruptedError

    with browser(settings, db) as client:
        client.post(SESSION)
        paths = [URL + "/" + upload(client, data).json()["id"] for _ in range(2)]
        client.post(paths[0] + "/start")
        reference = claim(factory)
        process(factory, reference)
        client.post(paths[1] + "/start")
        first = claim(factory)
        with pytest.raises(InterruptedError):
            process(factory, first, after_commit=stop)
        assert len(snapshot(first)) == client.get(paths[1]).json()["checkpoint"] == GROUP
        assert client.get(paths[1] + "/export").status_code == 409
        db.execute(jobs.update().where(jobs.c.import_id == first.import_id)
                   .values(updated_at=sa.func.now() - timedelta(minutes=1)))
        assert client.get(paths[1]).json()["status"] == "interrupted"
        second = claim(factory)
        assert second.attempt == 2 and second.checkpoint == GROUP
        assert not publish(factory, first, GROUP, prepare([["bad"]], first, GROUP, 2), False)
        process(factory, second)
        assert snapshot(reference) == snapshot(second)
        assert [row.ordinal for row in snapshot(second)] == list(range(1, 604))
        assert client.get(paths[0] + "/export").content == client.get(paths[1] + "/export").content


def test_changed_processor_and_exhausted_attempts_fail_closed(settings, db, monkeypatch):
    from app import worker

    with browser(settings, db) as client:
        client.post(SESSION)
        factory = factory_for(db)
        path = URL + "/" + upload(client).json()["id"]
        client.post(path + "/start")
        job = claim(factory)
        monkeypatch.setattr(worker, "SETTINGS", {**worker.SETTINGS, "parser": "unknown"})
        process(factory, job)
        failure = client.get(path).json()
        assert failure["status"] == "failed" and "settings" in failure["error"]
        assert client.get(path + "/export").status_code == 409
        second = URL + "/" + upload(client).json()["id"]
        client.post(second + "/start")
        db.execute(jobs.update().where(jobs.c.status == "queued").values(attempt=worker.MAX_ATTEMPTS))
        assert claim(factory) is None and client.get(second).json()["status"] == "failed"


def test_revocation_blocks_publication(settings, db):
    with browser(settings, db) as client:
        client.post(SESSION)
        path = URL + "/" + upload(client).json()["id"]
        client.post(path + "/start")
        factory = factory_for(db)
        job = claim(factory)
        assert client.delete(SESSION).status_code == 204
        process(factory, job)
        assert db.scalar(sa.select(jobs.c.checkpoint)) == 0
        assert db.scalar(sa.select(sa.func.count()).select_from(versions)) == 0


def test_quotas_allow_replay_before_rejecting_new_drafts(settings, db, monkeypatch):
    from app import imports as routes

    with browser(settings, db) as client:
        monkeypatch.setattr(routes, "MAX_IMPORTS", 1)
        client.post(SESSION)
        key = uuid4()
        first = upload(client, key=key)
        replay = upload(client, key=key)
        assert replay.status_code == 200 and first.json()["id"] == replay.json()["id"]
        assert upload(client).status_code == 429


def test_safe_headers_and_raw_result_fields(settings, db):
    with browser(settings, db) as client:
        client.post(SESSION)
        path = URL + "/" + upload(client, b'=id,note\n001,"   @SUM(A1)"\n').json()["id"]
        client.post(path + "/start")
        factory = factory_for(db)
        process(factory, claim(factory))
        assert client.get(path + "/results").json()["items"][0]["fields"] == ["001", "   @SUM(A1)"]
        assert client.get(path + "/export").content == b'"\'=id","note"\r\n"001","\'   @SUM(A1)"\r\n'
