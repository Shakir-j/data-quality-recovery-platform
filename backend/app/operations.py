"""Local worker evidence. PostgreSQL owns session lifetime and both timestamps."""
from contextlib import contextmanager
import time

import sqlalchemy as sa
from pydantic import BaseModel
from typing import Literal

INTERVAL = 5
STALE = 20
NAME = "dqp-import-worker-v1"


def notify_on_commit(request, db):
    # A client can disconnect before response delivery. Never wake before the
    # job is visible, and never depend on sending the HTTP acknowledgement.
    runner = getattr(request.app.state, "runner", None)
    if runner is not None:
        sa.event.listen(db, "after_commit", lambda session: runner.wake.set(), once=True)


class Service(BaseModel):
    worker: Literal["recent", "busy", "stale", "unavailable", "unknown"]


def state(age):
    if age is None:
        return "unavailable"
    return "recent" if 0 <= age <= STALE else "stale"


def signal_state():
    from .analysis import LEASE
    # Never expose PIDs, raw timestamps, other workspace activity or query text.
    return sa.text("""(
        SELECT CASE WHEN state_change >= clock_timestamp() - make_interval(secs => :stale)
                    THEN 'recent'
                    WHEN application_name = :active AND
                         state_change >= clock_timestamp() - make_interval(secs => :lease)
                    THEN 'busy' ELSE 'stale' END
        FROM pg_stat_activity
        WHERE datname = current_database() AND usename = current_user
          AND application_name IN (:name, :active)
        ORDER BY state_change DESC LIMIT 1
    )""").bindparams(name=NAME, active=NAME+"-analysis", stale=STALE,
                     lease=int(LEASE.total_seconds())).columns(state=sa.String).scalar_subquery()


def status(db):
    return Service(worker=db.scalar(sa.select(signal_state())) or "unavailable")


@contextmanager
def heartbeat(engine):
    # Reserve one session from the worker's own pool. No open transaction between
    # signals, and no thread that could continue reporting after the loop stalls.
    connection = None
    deadline = 0.

    def pulse(*, analysing=None):
        nonlocal connection, deadline
        if analysing is None and time.monotonic() < deadline:
            return
        deadline = time.monotonic()+INTERVAL
        try:
            if connection is None:
                connection = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
            connection.execute(sa.text("SELECT set_config('application_name', :name, false)"),
                               {"name": NAME+"-analysis" if analysing else NAME}).scalar()
        except sa.exc.SQLAlchemyError:
            # Diagnostics are optional. Reconnect on the next tick.
            if connection is not None:
                connection.invalidate()
                connection.close()
                connection = None

    try:
        yield pulse
    finally:
        if connection is not None:
            connection.invalidate()
            connection.close()
