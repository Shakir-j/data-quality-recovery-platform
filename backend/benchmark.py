"""Single-import scaling probe. Run as a separate process against a disposable local schema."""
import argparse
from contextlib import ExitStack
from datetime import timedelta
import json
import sys
from time import perf_counter, process_time
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app import analysis, csv_input, worker
from app.config import Settings
from app.database import jobs
from app.main import create_app
from check_reconciliation import size
from check_restart import BASE, POLICY, lab


def data(n):
    # The second half has references across the restart boundary.
    rows = ["order_id,customer,amount"]
    for i in range(n // 2):
        rows.append(f"{i},C{i%4},{i%97+1}.00")
    for i in range(n // 2):
        value = (f"C{i%4},{i%97+1}.0", "B,99", "A,-1", "B,0")[i % 4]
        rows.append(f"{i},{value}")
    return ("\n".join(rows)+"\n").encode()


def peak_mib():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD),
                        ("peak", ctypes.c_size_t), ("other", ctypes.c_size_t * 7)]

        counters = Counters()
        handle = wintypes.HANDLE(ctypes.windll.kernel32.GetCurrentProcess())
        if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), ctypes.sizeof(counters)):
            return round(counters.peak/2**20, 2)
    elif sys.platform.startswith("linux"):
        import resource
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024, 2)
    return None


class Interrupted(Exception):
    pass


def trial(n):
    timings = {}
    peak_commit = 0

    def timed(function, label):
        def run(*args, **kwargs):
            nonlocal peak_commit
            start = perf_counter()
            result = function(*args, **kwargs)
            duration = perf_counter()-start
            timings[label] = timings.get(label, 0)+duration
            if label == "publish":
                peak_commit = max(peak_commit, duration)
            return result
        return run

    def pause(end):
        if end == n//2:
            raise Interrupted

    with lab() as (engine, name), ExitStack() as instrumentation:
        with engine.begin() as db:
            assert db.scalar(sa.text("SELECT current_schema()")) == name
            if n > csv_input.MAX_ROWS:
                # Only this fresh schema and this process. Keep the byte ceiling.
                db.exec_driver_sql("ALTER TABLE imports DROP CONSTRAINT bounded_import")
                db.exec_driver_sql("ALTER TABLE imports ADD CONSTRAINT bounded_import CHECK "
                                   "(total BETWEEN 1 AND 100000 AND byte_count BETWEEN 1 AND 4194304)")
                instrumentation.enter_context(patch.object(csv_input, "MAX_ROWS", n))
                instrumentation.enter_context(patch.dict(worker.RECONCILIATION, max_rows=n))
            before = size(db)
        for obj, method, label in [(worker.Validator, "group", "validation"),
                                   (worker, "reconcile", "matching"), (worker, "publish", "publish")]:
            instrumentation.enter_context(patch.object(obj, method, timed(getattr(obj, method), label)))
        factory = sessionmaker(engine)
        settings = Settings.load()
        app = create_app(settings, test_connection=engine)
        raw = data(n)
        headers = {"Origin": settings.origin, "X-DQP-Request": "1"}
        with TestClient(app, base_url=settings.origin, headers=headers) as client:
            client.post("/api/v1/session").raise_for_status()
            start, cpu = perf_counter(), process_time()
            response = client.post(BASE+"?filename=benchmark.csv", content=raw, headers={
                "Content-Type": "text/csv", "Idempotency-Key": str(uuid4())}).raise_for_status()
            path = BASE+"/"+response.json()["id"]
            timings["ingest"] = perf_counter()-start
            saved = client.put(path+"/schema", json={"config_digest": None, "config": POLICY})
            digest = saved.raise_for_status().json()["config_digest"]
            client.post(path+"/start", params={"config_digest": digest}).raise_for_status()
            split = perf_counter()
            try:
                worker.process(factory, worker.claim(factory), pause)
            except Interrupted:
                with engine.begin() as db:
                    assert db.execute(jobs.update().where(jobs.c.checkpoint == n//2).values(
                        updated_at=sa.func.now()-timedelta(minutes=1))).rowcount == 1
            else:
                raise RuntimeError("Expected a simulated interruption")
            resume = perf_counter()
            job = worker.claim(factory)
            assert job.attempt == 2 and job.checkpoint == n//2
            worker.process(factory, job)
            end = perf_counter()
            timings.update(worker=end-split, resume_to_finish=end-resume, max_commit=peak_commit,
                           total=end-start, cpu=process_time()-cpu)
            stats = client.get(path+"/summary").raise_for_status().json()
            assert [stats[k] for k in ("accepted", "duplicate", "conflict", "invalid",
                                       "finding_count")] == [n//2, n//8, n//8, n//4, n//4]
            start = perf_counter()
            output = client.get(path+"/export?kind=accepted").raise_for_status()
            timings["csv"] = perf_counter()-start
            assert output.content.count(b"\n") == n//2+1
            if n <= 10000:
                start = perf_counter()
                url = path+"/analysis?revision=1"
                client.post(url).raise_for_status()
                assert analysis.run_once(factory)
                report = client.get(url).raise_for_status().json()["report"]
                assert report["accepted"] == n//2 and report["methods"]
                timings["analysis"] = perf_counter()-start
            with engine.connect() as db:
                growth = size(db)-before
            print(json.dumps(dict(records=n, input_bytes=len(raw), db_growth=int(growth), peak_mib=peak_mib(),
                                  rows_per_s=round(n/timings["total"]),
                                  seconds={k: round(v, 4) for k, v in timings.items()})), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("rows", type=int, choices=(1000, 10000, 100000))
    trial(parser.parse_args().rows)
