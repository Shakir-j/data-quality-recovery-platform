from datetime import timedelta

import sqlalchemy as sa

from .database import jobs

LEASE = timedelta(seconds=15)


def stale():
    return sa.and_(jobs.c.status == "running",
                   jobs.c.updated_at < sa.func.clock_timestamp() - LEASE)
