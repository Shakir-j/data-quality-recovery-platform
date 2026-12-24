"""Single-flight, revision-bound advisory jobs. Report and state commit together."""
from datetime import timedelta
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request

from .database import analysis as table, jobs, workspaces, versions
from .operations import notify_on_commit
from .imports import completed, confirmed, definition, effective, lookup

router = APIRouter(prefix="/imports/{import_id}/analysis", tags=["Analysis"])
LEASE = timedelta(seconds=90)
ACTIVE = ("queued", "running", "retry")
clock = sa.func.clock_timestamp
a = table.c


def scope(workspace, import_id, revision):
    return sa.and_(a.workspace_id == workspace, a.import_id == import_id, a.revision == revision)


def state(db, key, revision):
    row = db.execute(sa.select(table).where(key)).mappings().first()
    if not row:
        return dict(revision=revision, status="available", generation=0)
    return dict(revision=revision, status=row.status, attempt=row.attempt,
                generation=row.generation, report=row.report)


@router.get("")
def status(request: Request, import_id: UUID, revision: int = Query(ge=1, le=101)):
    """Read the report for a specific completed revision, including earlier reports."""
    with request.app.state.session() as db:
        workspace, item, _ = completed(request, db, import_id, revision)
        if not item.reconciled:
            raise HTTPException(409)
        return state(db, scope(workspace, import_id, revision), revision)


@router.post("", status_code=202)
def enqueue(request: Request, import_id: UUID, revision: int = Query(ge=1, le=101),
            retry_generation: int = Query(0, ge=0, le=2)):
    """Queue once for this revision. Use the failed generation for an explicit retry."""
    with request.app.state.session.begin() as db:
        workspace, item, _ = completed(request, db, import_id, lock=True)
        if not item.reconciled or item.revision != revision:
            raise HTTPException(409)
        key = scope(workspace, import_id, revision)
        previous = state(db, key, revision)
        if previous["status"] == "available" and not retry_generation:
            db.execute(table.insert().values(import_id=import_id, workspace_id=workspace,
                                             revision=revision, status="queued"))
        elif previous["status"] == "failed" and retry_generation == previous["generation"]:
            db.execute(table.update().where(key).values(
                status="queued", generation=retry_generation+1, attempt=0, updated_at=clock()))
        elif retry_generation >= previous["generation"]:
            raise HTTPException(409)
        notify_on_commit(request, db)
        return state(db, key, revision)


def current():
    return sa.and_(jobs.c.import_id == a.import_id, jobs.c.workspace_id == a.workspace_id,
                   jobs.c.status == "completed", jobs.c.revision == a.revision)


def live():
    return sa.and_(workspaces.c.id == a.workspace_id, workspaces.c.status == "active",
                   workspaces.c.expires_at > clock())


def claim(factory):
    delay = sa.case((a.attempt == 1, timedelta(seconds=2)), else_=timedelta(seconds=4))
    due = sa.or_(a.status == "queued",
                 sa.and_(a.status == "running", a.updated_at <= clock()-LEASE),
                 sa.and_(a.status == "retry", a.updated_at + delay <= clock()))
    with factory.begin() as db:
        job = db.execute(sa.select(table).join(jobs, current()).join(workspaces, live()).where(due)
                         .order_by(a.updated_at, a.import_id).limit(1)
                         .with_for_update(of=table, skip_locked=True)).mappings().first()
        if not job:
            return None
        update = table.update().where(scope(job.workspace_id, job.import_id, job.revision))
        if job.attempt >= 3:
            db.execute(update.values(status="failed", updated_at=clock()))
            return None
        return db.execute(update.values(status="running", attempt=job.attempt+1, updated_at=clock())
                          .returning(table)).mappings().one()


def publish(factory, job, report=None, retry=False):
    with factory.begin() as db:
        # Serialize with corrections and revocation before checking the lease.
        db.execute(sa.select(workspaces.c.id).where(workspaces.c.id == job.workspace_id).with_for_update())
        outcome = "completed" if report is not None else "retry" if retry and job.attempt < 3 else "failed"
        return db.execute(table.update().where(
            scope(job.workspace_id, job.import_id, job.revision),
            a.status == "running", a.generation == job.generation, a.attempt == job.attempt,
            a.updated_at > clock()-LEASE, sa.exists().where(current()), sa.exists().where(live())
        ).values(status=outcome, report=report, flagged=report["flagged"] if report else None,
                 updated_at=clock())).rowcount == 1


def run_once(factory, *, activity=None):
    job = claim(factory)
    if not job:
        return False
    if activity:
        activity(analysing=True)
    try:
        from .detection import analyse
        with factory() as db:
            item = lookup(db, job.workspace_id, job.import_id)
            if item.revision != job.revision:
                return True
            schema = confirmed(definition(db, job.workspace_id, job.import_id), item)
            query = effective(job.workspace_id, item).where(versions.c.outcome == "accepted")
            rows = db.execute(query.with_only_columns(versions.c.ordinal, versions.c.fields)).all()
            if len(rows) != item.counts()["accepted"]:
                raise ValueError("Inconsistent accepted population")
        report = analyse(schema, rows)
        publish(factory, job, report)
    except Exception as exc:
        from .worker import transient
        # An uncertain completion can never overwrite a committed report.
        publish(factory, job, retry=transient(exc))
    finally:
        if activity:
            activity(analysing=False)
    return True
