"""Opt-in process recovery experiment. Only the new, private test schema is writable."""
from contextlib import contextmanager
import csv
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter, sleep
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.csv_input import GROUP, digest
from app.database import imports, jobs, make_engine, versions
from app.job_state import stale
from app.main import create_app
from app.worker import claim, process

BASE = "/api/v1/imports"
POLICY = dict(business_key=[0], columns=[
    dict(name="order_id", kind="string", required=True),
    dict(name="customer", kind="string", required=True),
    dict(name="amount", kind="decimal", required=True, minimum="0", exclude_min=True)])


def local_engine(name):
    settings = Settings.load()
    if (not __debug__ or settings.production or settings.database.host != "127.0.0.1"
            or settings.database.port != 45432 or settings.database.database != "dataquality"
            or name != "recovery_" + UUID(name.removeprefix("recovery_")).hex):
        raise RuntimeError("Requires an isolated local recovery schema")
    engine = make_engine(settings)

    @sa.event.listens_for(engine, "do_connect")
    def scope(dialect, record, args, params):
        params["options"] += " -c search_path=" + name

    return engine


@contextmanager
def lab():
    # Separate connections and real COMMITs are necessary for process and lock tests.
    name = "recovery_" + uuid4().hex
    engine = local_engine(name)
    try:
        with engine.begin() as conn:
            conn.execute(sa.schema.CreateSchema(name))
            assert conn.scalar(sa.text("SELECT current_schema()")) == name
            cfg = Config("alembic.ini")
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
        try:
            yield engine, name
        finally:
            with engine.begin() as conn:
                conn.execute(sa.schema.DropSchema(name, cascade=True))
    finally:
        engine.dispose()


def workload():
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["order_id", "customer", "amount"])
    for i in range(1, 251):
        writer.writerow([f"{i:04}", "Client, A\nNorth" if i == 1 else "B", "10.00"])
    for i in range(150):
        writer.writerows([["0001", "Client, A\nNorth", "10.0"], ["0250", "B", "12"],
                          ["0001", "", "10"], ["0250", "B", "-1"], [f"{i+251:04}", "C", "3"]])
    return stream.getvalue().encode()


def submit(client):
    response = client.post(BASE + "?filename=recovery-demo.csv", content=workload(), headers={
        "Content-Type": "text/csv", "Idempotency-Key": str(uuid4())}).raise_for_status()
    path = BASE + "/" + response.json()["id"]
    saved = client.put(path + "/schema", json={"config_digest": None, "config": POLICY}).raise_for_status()
    client.post(path + "/start", params={"config_digest": saved.json()["config_digest"]}).raise_for_status()
    return path


def child(name, key, stop):
    engine = local_engine(name)
    factory = sessionmaker(engine)
    start = perf_counter()
    job = claim(factory, UUID(key))
    assert job

    def progress(n):
        if stop and n == GROUP:
            print(f"Committed {n}, worker {perf_counter()-start:.3f}s", flush=True)
            os._exit(72)  # Only this disposable worker exits.

    process(factory, job, after_commit=progress)
    print(f"Attempt {job.attempt} from {job.checkpoint}, worker {perf_counter()-start:.3f}s", flush=True)
    engine.dispose()


def launch(name, path, stop=False):
    start = perf_counter()
    result = subprocess.run([sys.executable, "-B", str(Path(__file__)), name,
                             path.split("/")[-1], "exit" if stop else "run"], timeout=60)
    assert result.returncode == (72 if stop else 0)
    return perf_counter() - start


def snapshot(engine, path):
    with engine.connect() as conn:
        key = UUID(path.split("/")[-1])
        return conn.execute(sa.select(
            versions.c.ordinal, versions.c.fields, versions.c.outcome, versions.c.empty_cells,
            versions.c.valid_from, versions.c.match_hash, versions.c.related_ordinal,
            versions.c.related_valid_from, versions.c.related_outcome
        ).where(versions.c.import_id == key).order_by(versions.c.ordinal)).all()


def compare(client, engine, paths):
    a, b = paths
    rows = snapshot(engine, a)
    assert rows == snapshot(engine, b)
    source = list(csv.reader(StringIO(workload().decode(), newline="")))[1:]
    assert len(rows) == len(source) == 1000
    for n, (row, raw) in enumerate(zip(rows, source, strict=True), 1):
        assert row.ordinal == n and row.fields == raw
        expected = ("accepted", None) if n <= GROUP else [
            ("duplicate", 1), ("conflict", 250), ("invalid", None), ("invalid", None),
            ("accepted", None)][(n-251) % 5]
        assert (row.outcome, row.related_ordinal) == expected
    items = [client.get(p).raise_for_status().json() for p in paths]
    assert [i["attempt"] for i in items] == [1, 2]
    for item in items:
        assert [item[k] for k in ("status", "total", "checkpoint", "processed", "rejected",
                                   "duplicates", "conflicts")] == ["completed", 1000, 1000, 700, 300, 150, 150]
    summaries = [client.get(p + "/summary").raise_for_status().json() for p in paths]
    assert summaries[0] == summaries[1]
    assert [summaries[0][k] for k in ("accepted", "finding_count", "missing", "invalid_by_column")] == [
        400, 300, [0, 150, 0], [0, 150, 150]]
    for kind in ("accepted", "duplicate", "conflict", "invalid", "findings", "reconciliation"):
        left, right = [client.get(p + "/export?kind=" + kind).raise_for_status() for p in paths]
        if kind in ("findings", "reconciliation"):
            x, y = left.json(), right.json()
            assert x.pop("import_id") == a.split("/")[-1] and y.pop("import_id") == b.split("/")[-1]
            assert x == y
        else:
            assert left.content == right.content
        print(kind, len(left.content), "bytes verified")


def experiment():
    with lab() as (engine, name):
        settings = Settings.load()
        with TestClient(create_app(settings, test_connection=engine), base_url=settings.origin,
                        headers={"Origin": settings.origin, "X-DQP-Request": "1"}) as client:
            client.post("/api/v1/session").raise_for_status()
            reference = submit(client)
            baseline = launch(name, reference)
            other = submit(client)
            interrupted = launch(name, other, stop=True)
            start = perf_counter()
            assert len(snapshot(engine, other)) == GROUP
            assert client.get(other + "/export").status_code == 409
            while client.get(other).raise_for_status().json()["status"] != "interrupted":
                assert perf_counter() - start < 25
                sleep(.2)
            wait = perf_counter() - start
            restart = launch(name, other)
            compare(client, engine, (reference, other))
            print(f"Uninterrupted {baseline:.3f}s, first child {interrupted:.3f}s, "
                  f"lease wait {wait:.3f}s, replacement {restart:.3f}s, "
                  f"total {interrupted+wait+restart:.3f}s. Zero unintended differences.")


def demo(web):
    """Serve the existing build on loopback. Only the CLI controls the test worker."""
    from threading import Thread
    from fastapi.staticfiles import StaticFiles
    import uvicorn

    class DemoSettings(Settings):
        cookie = "dqp_recovery_demo"

    data = workload()
    sample = web.parent / "recovery-demo.csv"
    if not sample.exists():
        with sample.open("xb") as file:
            file.write(data)
    if sample.is_symlink() or sample.read_bytes() != data:
        raise RuntimeError("Unexpected existing demo file. No changes made.")
    with lab() as (engine, name):
        settings = DemoSettings(Settings.load().database, "http://127.0.0.1:5174", False)
        app = create_app(settings, test_connection=engine)
        app.mount("/", StaticFiles(directory=web / "dist", html=True))
        server = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=5174, access_log=False, log_level="warning"))
        thread = Thread(target=server.run)
        thread.start()
        try:
            while not server.started:
                if not thread.is_alive():
                    raise RuntimeError("Demo server unavailable")
                sleep(.1)
            print(f"Temporary demo {settings.origin} - use only {sample}", flush=True)
            input("Confirm the sample import in the browser, then press Enter here. ")
            with engine.connect() as conn:
                key = conn.scalar(sa.select(jobs.c.import_id).join(imports).where(
                    jobs.c.status == "queued", imports.c.fingerprint == digest(data)))
            if not key:
                raise RuntimeError("No queued recovery-demo.csv in the temporary workspace.")
            path = BASE + "/" + str(key)
            launch(name, path, stop=True)
            input("Wait for Interrupted in the browser, then press Enter to resume. ")
            with engine.connect() as conn:
                deadline = perf_counter() + 25
                while not conn.scalar(sa.select(stale()).where(jobs.c.import_id == key)):
                    conn.rollback()
                    if perf_counter() > deadline:
                        raise RuntimeError("Demo worker lease did not expire")
                    sleep(.5)
            launch(name, path)
            input("Review the recovered import. Press Enter to close this temporary demo. ")
        finally:
            server.should_exit = True
            thread.join()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--demo":
        demo(Path(sys.argv[2]))
    elif len(sys.argv) == 4:
        child(sys.argv[1], sys.argv[2], sys.argv[3] == "exit")
    else:
        experiment()
