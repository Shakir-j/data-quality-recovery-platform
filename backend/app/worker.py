"""One polling process. Compute outside transactions and publish contiguous groups."""
from itertools import islice
import json
import time

import polars as pl
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from . import json_input, operations
from .config import Settings
from .csv_input import GROUP, SETTINGS, InvalidCSV, digest, records, settings_digest
from .database import chunks, configs, findings, imports, jobs, make_engine, versions, workspaces
from .job_state import LEASE, LIMIT_MESSAGE, MAX_ATTEMPTS, retry_due, stale
from .reconciliation import reconcile
from .validation import RECONCILIATION, Schema, VALIDATION, Validator

RENEW_AFTER = LEASE.total_seconds() / 3


def active():
    return sa.and_(workspaces.c.id == jobs.c.workspace_id, workspaces.c.status == "active",
                   workspaces.c.expires_at > sa.func.clock_timestamp())


def claim(factory, import_id=None):
    with factory.begin() as db:
        query = (sa.select(jobs).join(workspaces, active())
                 .where(sa.or_(jobs.c.status == "queued", stale(), retry_due()))
                 .order_by(jobs.c.updated_at, jobs.c.import_id).limit(1)
                 .with_for_update(of=jobs, skip_locked=True))
        if import_id is not None:
            query = query.where(jobs.c.import_id == import_id)
        job = db.execute(query).mappings().first()
        if not job:
            return None
        update = jobs.update().where(jobs.c.import_id == job.import_id,
                                     jobs.c.workspace_id == job.workspace_id, sa.exists().where(active()))
        if job.attempt >= MAX_ATTEMPTS:
            db.execute(update.values(status="failed", error=LIMIT_MESSAGE,
                                     updated_at=sa.func.clock_timestamp()))
            return None
        return db.execute(update.values(status="running", attempt=job.attempt + 1,
                                        updated_at=sa.func.clock_timestamp(), error=None)
                          .returning(jobs)).mappings().first()


def owned(job, checkpoint):
    return sa.and_(jobs.c.import_id == job.import_id, jobs.c.workspace_id == job.workspace_id,
                   jobs.c.attempt == job.attempt, jobs.c.checkpoint == checkpoint,
                   jobs.c.config_digest.is_not_distinct_from(job.config_digest),
                   jobs.c.status == "running", ~stale())


def lock_workspace(db, job):
    return db.scalar(sa.select(workspaces.c.id).where(
        workspaces.c.id == job.workspace_id, workspaces.c.status == "active",
        workspaces.c.expires_at > sa.func.clock_timestamp()).with_for_update())


def renew(factory, job, checkpoint):
    # Only the job is locked. Never resurrect an expired lease.
    with factory.begin() as db:
        return db.execute(jobs.update().where(owned(job, checkpoint), sa.exists().where(active()))
                          .values(updated_at=sa.func.clock_timestamp())).rowcount == 1


def stop_attempt(factory, job, checkpoint, message=None):
    """A transient interruption schedules a new claim. Permanent failures stay terminal."""
    if message is None and job.attempt >= MAX_ATTEMPTS:
        message = LIMIT_MESSAGE
    with factory.begin() as db:
        if not lock_workspace(db, job):
            return False
        return db.execute(jobs.update().where(owned(job, checkpoint), sa.exists().where(active()))
                          .values(status="failed" if message else "interrupted", error=message,
                                  updated_at=sa.func.clock_timestamp())).rowcount == 1


def transient(exc):
    if isinstance(exc, (sa.exc.TimeoutError, ConnectionError, TimeoutError)):
        return True
    if not isinstance(exc, sa.exc.DBAPIError):
        return False
    code = getattr(exc.orig, "sqlstate", None)
    if exc.connection_invalidated:
        return True
    if not code:
        return isinstance(exc, (sa.exc.OperationalError, sa.exc.InterfaceError))
    return code.startswith("08") or code in {
        "40001", "40003", "40P01", "55P03", "57014", "57P01", "57P02", "57P03", "53300",
    }


def prepare(rows, job, start, width):
    # List of strings keeps leading zeros, empty strings and even ragged rows intact.
    frame = pl.DataFrame({"fields": rows}, schema={"fields": pl.List(pl.String)})
    metrics = frame.select(pl.col("fields").list.len().alias("width"),
                           pl.col("fields").list.count_matches("").alias("empty"))
    return [dict(workspace_id=job.workspace_id, import_id=job.import_id, ordinal=start + i,
                 valid_from=1, fields=list(row), empty_cells=empty,
                 **({"value_types": row.value_types} if isinstance(row, json_input.Row) else {}),
                 outcome="processed" if size == width else "wrong_width")
            for i, (row, (size, empty)) in enumerate(zip(rows, metrics.iter_rows(), strict=True), 1)]


def merge_profile(previous, delta):
    if not previous:
        return delta
    for name in ("missing", "invalid_by_column"):
        delta[name] = [a + b for a, b in zip(previous[name], delta[name], strict=True)]
    for key, count in previous["counts"].items():
        delta["counts"][key] = delta["counts"].get(key, 0) + count
    return delta


def publish(factory, job, checkpoint, group, final, validation=None):
    with factory.begin() as db:
        # Acquire the workspace before the job, including at the final commit.
        ws = lock_workspace(db, job)
        condition = owned(job, checkpoint)
        current = db.execute(sa.select(jobs.c.profile)
                             .where(condition).with_for_update()).first() if ws else None
        if not current:
            return False
        if bool(job.config_digest) != (validation is not None):
            raise InvalidCSV("Missing validation configuration.")
        db.execute(versions.insert(), group)
        changes = {}
        if validation is not None:
            issues, delta = validation
            if issues:
                db.execute(findings.insert(), issues)
            changes["profile"] = merge_profile(current.profile, delta)
        for outcome, name in (("duplicate", "duplicates"), ("conflict", "conflicts")):
            count = sum(row["outcome"] == outcome for row in group)
            if count:
                changes[name] = jobs.c[name] + count
        bad = sum(row["outcome"] in ("wrong_width", "invalid") for row in group)
        # The row lock prevents revocation, but time can still cross expiry during the insert.
        updated = db.execute(jobs.update().where(condition, sa.exists().where(active())).values(
            checkpoint=checkpoint + len(group), processed=jobs.c.processed + len(group) - bad,
            rejected=jobs.c.rejected + bad, status="completed" if final else "running",
            updated_at=sa.func.clock_timestamp(), **changes))
        if updated.rowcount != 1:
            db.rollback()
            return False
    return True


def verify_prefix(db, job, item, schema):
    """On reclaim, check the durable prefix before skipping logical records."""
    if not job.checkpoint and job.attempt == 1:
        return
    rows = sa.select(versions.c.outcome, sa.func.count(), sa.func.max(versions.c.ordinal)).where(
        versions.c.import_id == job.import_id, versions.c.workspace_id == job.workspace_id
    ).group_by(versions.c.outcome)
    counts = {name: (n, last) for name, n, last in db.execute(rows)}
    if schema and schema.business_key is not None:
        expected = dict(accepted=job.processed - job.duplicates - job.conflicts,
                        duplicate=job.duplicates, conflict=job.conflicts, invalid=job.rejected)
    elif schema:
        expected = dict(valid=job.processed, invalid=job.rejected)
    else:
        expected = dict(processed=job.processed, wrong_width=job.rejected)
    # Positive unique ordinals, count and maximum together prove contiguity.
    if (job.checkpoint >= item.total or job.checkpoint % GROUP
            or {k: n for k, (n, _) in counts.items()} != {k: n for k, n in expected.items() if n}
            or any(last > job.checkpoint for _, last in counts.values())):
        raise InvalidCSV("Saved progress is inconsistent. Start a new import.")
    if schema and job.checkpoint:
        affected, issues = db.execute(sa.select(
            sa.func.count(), sa.func.sum(sa.func.cardinality(findings.c["keys"]))
        ).where(findings.c.import_id == job.import_id)).one()
        if (not job.profile or affected != job.rejected
                or (issues or 0) != sum(job.profile["counts"].values())):
            raise InvalidCSV("Saved findings are inconsistent. Start a new import.")


def committed(factory, job, end, final):
    # Use a fresh transaction after an uncertain commit. Never replay an INSERT blindly.
    with factory() as db:
        return db.scalar(sa.select(jobs.c.checkpoint).where(
            jobs.c.workspace_id == job.workspace_id, jobs.c.import_id == job.import_id,
            jobs.c.attempt == job.attempt, jobs.c.config_digest.is_not_distinct_from(job.config_digest),
            jobs.c.status == ("completed" if final else "running"))) == end


def process(factory, job, after_commit=None):
    checkpoint = job.checkpoint
    renewed = time.monotonic()

    def eligible():
        nonlocal renewed
        if time.monotonic() - renewed < RENEW_AFTER:
            return True
        renewed = time.monotonic()
        return renew(factory, job, checkpoint)

    try:
        with factory() as db:
            item = db.execute(sa.select(imports).where(
                imports.c.id == job.import_id, imports.c.workspace_id == job.workspace_id
            )).mappings().one()
            schema = None
            if job.config_digest:
                definition = db.scalar(sa.select(configs.c.definition).where(
                    configs.c.import_id == item.id, configs.c.workspace_id == item.workspace_id,
                    configs.c.config_digest == job.config_digest))
                try:
                    schema = Schema.model_validate(definition)
                except ValueError:
                    raise InvalidCSV("Frozen validation settings are unavailable.") from None
                if (json_input.config_digest(schema, item.settings["parser"]) != job.config_digest
                        or [c.name for c in schema.columns] != item.columns):
                    raise InvalidCSV("Frozen validation settings changed.")
            verify_prefix(db, job, item, schema)
            raw = b"".join(db.scalars(sa.select(chunks.c.payload).where(
                chunks.c.import_id == item.id, chunks.c.workspace_id == item.workspace_id
            ).order_by(chunks.c.sequence)))
        expected = SETTINGS
        adapter = records
        if schema:
            expected = VALIDATION if schema.business_key is None else RECONCILIATION
            if schema.business_key is not None and item.settings.get("parser") == json_input.SETTINGS["parser"]:
                expected, adapter = json_input.SETTINGS, json_input.records
        if (len(raw) != item.byte_count or digest(raw) != item.fingerprint
                or settings_digest(item.settings) != item.settings_digest
                or item.settings != expected):
            raise InvalidCSV("Source or processing settings changed. Upload the original file again.")
        validator = Validator(schema) if schema else None
        reader = adapter(raw)
        if next(reader) != item.columns:
            raise InvalidCSV("Header verification failed.")
        # Replay the parser, skipping only committed logical records, never physical lines.
        for i in range(checkpoint):
            if i % GROUP == 0 and not eligible():
                return
            next(reader)
        while rows := list(islice(reader, GROUP)):
            end = checkpoint + len(rows)
            final = end == item.total
            if end > item.total or (final and next(reader, None) is not None):
                raise InvalidCSV("Record count changed during processing.")
            group = prepare(rows, job, checkpoint, len(item.columns))
            validation = validator.group(group) if validator else None
            if not eligible():
                return
            if schema and schema.business_key is not None:
                reconcile(factory, job, checkpoint, group, schema)
            if not eligible():
                return
            renewed = time.monotonic()
            try:
                if not publish(factory, job, checkpoint, group, final, validation):
                    return
            except (sa.exc.SQLAlchemyError, ConnectionError, TimeoutError) as exc:
                if not transient(exc) or not committed(factory, job, end, final):
                    raise
            checkpoint = end
            if after_commit:
                after_commit(checkpoint)
            if final:
                return
        raise InvalidCSV("Source ended before all records were accounted for.")
    except (InvalidCSV, StopIteration) as exc:
        stop_attempt(factory, job, checkpoint, str(exc) or "Source verification failed.")


def run_once(factory, import_id=None, *, pulse=None):
    job = claim(factory, import_id)
    if not job:
        return False
    checkpoint = job.checkpoint

    def remember(end):
        nonlocal checkpoint
        checkpoint = end
        if pulse:
            pulse()

    try:
        process(factory, job, after_commit=remember)
    except Exception as exc:
        retry = transient(exc)
        print(json.dumps({"attempt_error": type(exc).__name__, "retryable": retry}), flush=True)
        # If storage is still offline, the lease will expire. A late failure cannot
        # overwrite a group that committed beyond the last acknowledged checkpoint.
        stop_attempt(factory, job, checkpoint, None if retry else
                     "Processing failed a consistency check. Review the file before starting a new import.")
    return True


def serve(factory, pulse):
    from .analysis import run_once as analyse_once
    delay = 1
    try:
        while True:
            try:
                ingested = run_once(factory, pulse=pulse)
                analysed = analyse_once(factory, activity=pulse)
                pulse()
                if not analysed and not ingested:
                    time.sleep(1)
                delay = 1
            except Exception as exc:
                # Claim or failure recording unavailable. Back off the service poll,
                # independently of the finite per-job attempt budget.
                print(json.dumps({"worker_error": type(exc).__name__}), flush=True)
                time.sleep(delay)
                delay = min(delay * 2, 30)
    except KeyboardInterrupt:
        pass


def main():
    engine = make_engine(Settings.load())
    try:
        with operations.heartbeat(engine) as pulse:
            serve(sessionmaker(engine), pulse)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
