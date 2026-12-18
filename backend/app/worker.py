"""One polling process. Compute outside transactions and publish contiguous groups."""
from itertools import islice
import json
import time

import polars as pl
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from .config import Settings
from .csv_input import GROUP, SETTINGS, InvalidCSV, digest, records, settings_digest
from .database import chunks, configs, findings, imports, jobs, make_engine, versions, workspaces
from .job_state import stale
from .reconciliation import reconcile
from .validation import RECONCILIATION, Schema, VALIDATION, Validator

MAX_ATTEMPTS = 5


def active():
    return sa.and_(workspaces.c.id == jobs.c.workspace_id, workspaces.c.status == "active",
                   workspaces.c.expires_at > sa.func.clock_timestamp())


def claim(factory, import_id=None):
    with factory.begin() as db:
        query = (sa.select(jobs).join(workspaces, active())
                 .where(sa.or_(jobs.c.status == "queued", stale()))
                 .order_by(jobs.c.updated_at, jobs.c.import_id).limit(1)
                 .with_for_update(of=jobs, skip_locked=True))
        if import_id is not None:
            query = query.where(jobs.c.import_id == import_id)
        job = db.execute(query).mappings().first()
        if not job:
            return None
        update = jobs.update().where(jobs.c.import_id == job.import_id)
        if job.attempt >= MAX_ATTEMPTS:
            db.execute(update.values(status="failed", error="Retry limit reached. Start a new import."))
            return None
        return db.execute(update.values(status="running", attempt=job.attempt + 1,
                                        updated_at=sa.func.clock_timestamp(), error=None)
                          .returning(jobs)).mappings().one()


def owned(job, checkpoint):
    return sa.and_(jobs.c.import_id == job.import_id, jobs.c.workspace_id == job.workspace_id,
                   jobs.c.attempt == job.attempt, jobs.c.checkpoint == checkpoint,
                   jobs.c.status == "running", ~stale())


def prepare(rows, job, start, width):
    # List of strings keeps leading zeros, empty strings and even ragged rows intact.
    frame = pl.DataFrame({"fields": rows}, schema={"fields": pl.List(pl.String)})
    metrics = frame.select(pl.col("fields").list.len().alias("width"),
                           pl.col("fields").list.count_matches("").alias("empty"))
    return [dict(workspace_id=job.workspace_id, import_id=job.import_id, ordinal=start + i,
                 valid_from=1, fields=row, empty_cells=empty,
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
        ws = db.scalar(sa.select(workspaces.c.id).where(
            workspaces.c.id == job.workspace_id, workspaces.c.status == "active",
            workspaces.c.expires_at > sa.func.clock_timestamp()).with_for_update())
        condition = owned(job, checkpoint)
        current = db.execute(sa.select(jobs.c.profile, jobs.c.config_digest)
                             .where(condition).with_for_update()).first() if ws else None
        if not current or current.config_digest != job.config_digest:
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


def process(factory, job, after_commit=None):
    checkpoint = job.checkpoint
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
                if schema.fingerprint() != job.config_digest or [c.name for c in schema.columns] != item.columns:
                    raise InvalidCSV("Frozen validation settings changed.")
            raw = b"".join(db.scalars(sa.select(chunks.c.payload).where(
                chunks.c.import_id == item.id, chunks.c.workspace_id == item.workspace_id
            ).order_by(chunks.c.sequence)))
        expected = SETTINGS
        if schema:
            expected = VALIDATION if schema.business_key is None else RECONCILIATION
        if (len(raw) != item.byte_count or digest(raw) != item.fingerprint
                or settings_digest(item.settings) != item.settings_digest
                or item.settings != expected):
            raise InvalidCSV("Source or processing settings changed. Upload the original file again.")
        validator = Validator(schema) if schema else None
        reader = records(raw)
        if next(reader) != item.columns:
            raise InvalidCSV("Header verification failed.")
        # Replay the parser, skipping only committed logical records, never physical lines.
        for _ in range(checkpoint):
            next(reader)
        while rows := list(islice(reader, GROUP)):
            end = checkpoint + len(rows)
            final = end == item.total
            if end > item.total or (final and next(reader, None) is not None):
                raise InvalidCSV("Record count changed during processing.")
            group = prepare(rows, job, checkpoint, len(item.columns))
            validation = validator.group(group) if validator else None
            if schema and schema.business_key is not None:
                reconcile(factory, job, checkpoint, group, schema)
            if not publish(factory, job, checkpoint, group, final, validation):
                return
            checkpoint = end
            if after_commit:
                after_commit(checkpoint)
            if final:
                return
        raise InvalidCSV("Source ended before all records were accounted for.")
    except (InvalidCSV, StopIteration) as exc:
        with factory.begin() as db:
            db.execute(jobs.update().where(owned(job, checkpoint)).values(
                status="failed", error=str(exc) or "Source verification failed.",
                updated_at=sa.func.clock_timestamp()))


def main():
    engine = make_engine(Settings.load())
    factory = sessionmaker(engine)
    try:
        while True:
            try:
                job = claim(factory)
                if job:
                    process(factory, job)
                else:
                    time.sleep(1)
            except Exception as exc:
                # A lost commit acknowledgement is resolved by reading the durable checkpoint.
                print(json.dumps({"worker_error": type(exc).__name__}), flush=True)
                time.sleep(3)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
