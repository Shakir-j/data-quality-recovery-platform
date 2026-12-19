from datetime import timedelta

import sqlalchemy as sa

from .database import jobs

LEASE = timedelta(seconds=15)
RETRY_DELAYS = (2, 4, 8, 16)
MAX_ATTEMPTS = 1 + len(RETRY_DELAYS)
LIMIT_MESSAGE = "Retry limit reached. Start a new import."


def stale():
    return sa.and_(jobs.c.status == "running",
                   jobs.c.updated_at < sa.func.clock_timestamp() - LEASE)


def retry_due():
    # Use the database clock for both scheduling and eligibility, even after restart.
    delay = sa.case({i: timedelta(seconds=s) for i, s in enumerate(RETRY_DELAYS, 1)},
                    value=jobs.c.attempt, else_=timedelta(0))
    return sa.and_(jobs.c.status == "interrupted",
                   jobs.c.updated_at + delay <= sa.func.clock_timestamp())
