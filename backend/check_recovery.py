"""Opt-in local workload check. Run before starting the regular worker."""
from io import StringIO
import csv
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.config import Settings
from app.csv_input import GROUP
from app.database import jobs, make_engine, versions
from app.main import app
from app.worker import claim, process, stale

config = Settings.load()
assert __debug__ and not config.production and config.database.host == "127.0.0.1"
assert config.database.database == "dataquality" and config.database.port == 45432
engine = make_engine(config)
factory = sessionmaker(engine)
base = "/api/v1/imports"


def workload(n):
    buf = StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(["id", "city", "notes", "quantity"])
    for i in range(n):
        writer.writerow([f"{i:06}", "Kochi", f"Order, {i}\ncontinued", str(i % 17)]
                        if i % 23 else ["short"])
    return buf.getvalue().encode()


def create(client, data):
    result = client.post(base + "?filename=synthetic.csv", content=data, headers={
        "Idempotency-Key": str(uuid4()), "Content-Type": "text/csv"})
    assert result.status_code == 201
    key = UUID(result.json()["id"])
    config = {"columns": [{"name": name, "kind": "string"} for name in result.json()["columns"]]}
    saved = client.put(f"{base}/{key}/schema", json={"config_digest": None, "config": config})
    assert saved.status_code == 200
    assert client.post(f"{base}/{key}/start", params={"config_digest": saved.json()["config_digest"]}).status_code == 202
    return key


def snapshot(key):
    with factory() as db:
        return db.execute(sa.select(versions.c.ordinal, versions.c.fields, versions.c.outcome,
                                    versions.c.empty_cells).where(versions.c.import_id == key)
                          .order_by(versions.c.ordinal)).all()


def interrupted_process(key):
    job = claim(factory, key)
    assert job and job.checkpoint == 0

    def interrupt(checkpoint):
        if checkpoint == GROUP:
            os._exit(72)  # Abort only this dedicated child, immediately after a real commit.

    process(factory, job, after_commit=interrupt)
    raise RuntimeError("No interruption")


def check(client):
    assert client.post("/api/v1/session").status_code == 201
    try:
        for n in (100, 1000, 10000):
            data = workload(n)
            cpu, start = time.process_time(), time.perf_counter()
            key = create(client, data)
            split = time.perf_counter()
            job = claim(factory, key)
            assert job
            process(factory, job)
            end = time.perf_counter()
            used = time.process_time() - cpu
            item = client.get(f"{base}/{key}").json()
            assert item["checkpoint"] == n == item["rejected"] + item["processed"]
            assert item["status"] == "completed" and item["rejected"] == (n + 22) // 23
            print(f"{n} rows, {len(data)} bytes, upload+queue {split-start:.3f}s, "
                  f"worker {end-split:.3f}s, CPU {used:.3f}s, "
                  f"processed {item['processed']}, wrong width {item['rejected']}", flush=True)
            if n == 1000:
                other = create(client, data)
                result = subprocess.run([sys.executable, "-B", str(Path(__file__)), str(other)],
                                        timeout=60)
                assert result.returncode == 72 and len(snapshot(other)) == GROUP
                assert client.get(f"{base}/{other}/export").status_code == 409
                deadline = time.monotonic() + 25
                with factory() as db:
                    while not db.scalar(sa.select(stale()).where(jobs.c.import_id == other)):
                        assert time.monotonic() < deadline
                        time.sleep(.5)
                retry = claim(factory, other)
                assert retry and retry.attempt == 2 and retry.checkpoint == GROUP
                process(factory, retry)
                recovered = snapshot(other)
                assert recovered == snapshot(key)
                assert [r.ordinal for r in recovered] == list(range(1, n + 1))
                exports = [client.get(f"{base}/{k}/export") for k in (key, other)]
                assert all(r.status_code == 200 for r in exports)
                assert exports[0].content == exports[1].content
                print(f"Child exit 72 at {GROUP}, attempt 2 matched {n} ordinals, fields, "
                      f"outcomes and {len(exports[0].content)} export bytes.", flush=True)
    finally:
        client.delete("/api/v1/session")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        interrupted_process(UUID(sys.argv[1]))
    else:
        with TestClient(app, base_url=config.origin,
                        headers={"Origin": config.origin, "X-DQP-Request": "1"}) as client:
            check(client)
