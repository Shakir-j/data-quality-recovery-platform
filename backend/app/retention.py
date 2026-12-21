"""Operator-only retention. No scheduler or web endpoint. Default to a read-only plan."""
import argparse
import json

import sqlalchemy as sa

from .config import Settings
from .database import (analysis, chunks, configs, corrections, findings, imports, jobs,
                       make_engine, ready, receipts, versions, workspaces)


def candidates():
    # Revocation ends access immediately but never moves the deletion deadline earlier.
    cutoff = sa.func.now() - sa.text("interval '24 hours'")
    query = sa.select(workspaces.c.id).where(workspaces.c.expires_at <= cutoff)
    for table, states in ((jobs, ("queued", "running", "interrupted")),
                          (analysis, ("queued", "running", "retry"))):
        query = query.where(~sa.exists().where(
            table.c.workspace_id == workspaces.c.id, table.c.status.in_(states),
            table.c.updated_at > cutoff))
    return query.order_by(workspaces.c.expires_at, workspaces.c.id)


def plan(db):
    eligible = candidates().subquery()
    return dict(eligible=db.scalar(sa.select(sa.func.count()).select_from(eligible)),
                imports=db.scalar(sa.select(sa.func.count()).select_from(imports.join(
                    eligible, imports.c.workspace_id == eligible.c.id))))


def reclaim_one(db):
    """One transaction, one import or empty workspace. Caller owns commit/rollback."""
    workspace = db.scalar(candidates().limit(1).with_for_update(skip_locked=True))
    if workspace is None:
        return None
    # Claims and heartbeats can lock a job alone. Never wait behind either.
    for table in (jobs, analysis):
        db.execute(sa.select(table.c.import_id).where(table.c.workspace_id == workspace)
                   .order_by(table.c.import_id).with_for_update(nowait=True)).all()
    if not db.scalar(candidates().where(workspaces.c.id == workspace)):
        return None
    target = imports.c.workspace_id == workspace
    item = db.scalar(sa.select(imports.c.id).where(target).order_by(
        imports.c.created_at, imports.c.id).limit(1).with_for_update(nowait=True))
    if item:
        db.scalar(sa.func.set_config("dqp.reclaim_workspace", str(workspace), True))
        # Remove the completed job before its guarded revisions. Keep all FKs enabled.
        for table in (analysis, jobs, corrections, findings, versions, configs, receipts, chunks):
            db.execute(table.delete().where(table.c.workspace_id == workspace,
                                            table.c.import_id == item))
        db.execute(imports.delete().where(target, imports.c.id == item))
        db.scalar(sa.func.set_config("dqp.reclaim_workspace", "", True))
    empty = not db.scalar(sa.select(sa.exists().where(target)))
    if empty:
        db.execute(workspaces.delete().where(workspaces.c.id == workspace))
    return int(item is not None), int(empty)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Permanently delete eligible data")
    parser.add_argument("--limit", type=int, choices=range(1, 21), default=1)
    args = parser.parse_args()
    engine = make_engine(Settings.load())
    try:
        with engine.begin() as db:
            db.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            if not ready(db):
                raise SystemExit("Migrate the database before checking retention.")
            print(json.dumps({"dry_run": not args.apply, **plan(db)}))
        if args.apply:
            for _ in range(args.limit):
                with engine.begin() as db:
                    db.exec_driver_sql("SET LOCAL lock_timeout = '500ms'")
                    result = reclaim_one(db)
                if result is None:
                    print("No eligible unlocked work.")
                    break
                print(json.dumps(dict(imports_removed=result[0], workspaces_removed=result[1])))
    except sa.exc.SQLAlchemyError as exc:
        raise SystemExit(f"Retention stopped ({type(exc).__name__}). Check the plan before retrying.") from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
