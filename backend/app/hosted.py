"""One supervised queue consumer inside the single hosted web process."""
from threading import Event, Thread
import json
import time

import sqlalchemy as sa

from . import analysis, operations
from .database import jobs, workspaces


def pending(factory):
    # Includes delayed retries and unexpired claims left by a previous process.
    a = analysis.table
    imports = sa.select(jobs.c.import_id).join(workspaces, jobs.c.workspace_id == workspaces.c.id).where(
        workspaces.c.status == "active", workspaces.c.expires_at > sa.func.clock_timestamp(),
        jobs.c.status.in_(("queued", "interrupted", "running")))
    reports = sa.select(a.c.import_id).join(jobs, analysis.current()).join(
        workspaces, analysis.live()).where(a.c.status.in_(analysis.ACTIVE))
    with factory() as db:
        return db.scalar(sa.select(sa.or_(imports.exists(), reports.exists())))


class Shutdown(BaseException):
    """Exit after a committed checkpoint without treating shutdown as a job failure."""


class Runner:
    def __init__(self, factory):
        self.factory = factory
        self.wake = Event()
        self.stop = Event()
        self.progress = (time.monotonic(), False)
        self.thread = Thread(target=self.run, daemon=True, name="queue")

    def pulse(self, *, analysing=False):
        self.progress = (time.monotonic(), analysing)
        if self.stop.is_set():
            raise Shutdown

    def status(self):
        last, analysing = self.progress
        age = time.monotonic() - last
        state = operations.state(age)
        if analysing and operations.STALE < age <= analysis.LEASE.total_seconds():
            state = "busy"
        if not self.thread.is_alive() or self.stop.is_set():
            state = "unavailable"
        return operations.Service(worker=state)

    def healthy(self):
        # Allow bounded compute and database backoff. Never renew a job lease here.
        return (self.thread.is_alive() and not self.stop.is_set()
                and time.monotonic() - self.progress[0] < 120)

    def close(self):
        self.stop.set()
        self.wake.set()
        self.thread.join(timeout=12)

    def run(self):
        from .worker import run_once
        delay = 1
        while not self.stop.is_set():
            try:
                self.wake.clear()
                self.pulse()
                processed = run_once(self.factory, pulse=self.pulse)
                self.pulse()
                analysed = analysis.run_once(self.factory, activity=self.pulse)
                self.pulse()
                delay = 1
                if processed or analysed:
                    continue
                if pending(self.factory):
                    self.wake.wait(2)
                else:
                    # No SQL while idle. A committed submission sets a sticky event.
                    while not self.wake.wait(5):
                        self.pulse()
            except Shutdown:
                return
            except Exception as exc:
                print(json.dumps({"queue_error": type(exc).__name__}), flush=True)
                self.stop.wait(delay)
                delay = min(30, delay * 2)
