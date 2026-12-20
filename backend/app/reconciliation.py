"""Compare exact typed values. SHA-256 only narrows the database search."""
import hashlib
import json

import sqlalchemy as sa

from .database import versions


def scalar(column, raw):
    text = column.normalize(raw)
    if not text or text in column.markers:
        return None
    value = column.parse(text)
    if column.kind in ("integer", "decimal"):
        if not value:
            return "0"
        digits = format(value, "f")
        return digits.rstrip("0").rstrip(".") if "." in digits else digits
    if column.kind in ("date", "datetime"):
        return value.isoformat()
    return value


def canonical(schema, fields):
    return tuple((c.kind, scalar(c, raw)) for c, raw in zip(schema.columns, fields, strict=True))


def identity(schema, values):
    return tuple(values[i] for i in schema.business_key) if schema.business_key else values


def fingerprint(key):
    return hashlib.sha256(json.dumps(key, ensure_ascii=False, separators=(",", ":")).encode()).digest()


def candidates(job, checkpoint, hashes):
    # Literal predicate also lets generic prepared plans use the partial index.
    return sa.select(versions.c.ordinal, versions.c.valid_from, versions.c.fields).where(
        versions.c.workspace_id == job.workspace_id, versions.c.import_id == job.import_id,
        versions.c.outcome == sa.literal_column("'accepted'"), versions.c.valid_from == 1,
        versions.c.ordinal <= checkpoint, versions.c.match_hash.in_(hashes)
    ).order_by(versions.c.ordinal).execution_options(yield_per=250)


def reconcile(factory, job, checkpoint, rows, schema):
    pending = []
    wanted = set()
    hashes = set()
    for row in rows:
        row.update(match_hash=None, related_ordinal=None, related_valid_from=None, related_outcome=None)
        if row["outcome"] == "invalid":
            continue
        values = canonical(schema, row["fields"])
        key = identity(schema, values)
        row["match_hash"] = fingerprint(key)
        hashes.add(row["match_hash"])
        wanted.add(key)
        pending.append((row, values, key))

    accepted = {}
    if checkpoint and hashes:
        # Stream even a colliding bucket. Retain at most one exact match per requested key.
        with factory() as db, db.execute(candidates(job, checkpoint, hashes)) as prior:
            for candidate in prior:
                values = canonical(schema, candidate.fields)
                key = identity(schema, values)
                if key in wanted:
                    accepted.setdefault(key, (candidate.ordinal, candidate.valid_from, values))

    for row, values, key in pending:
        classify(row, values, accepted.get(key))
        if row["outcome"] == "accepted":
            accepted[key] = (row["ordinal"], row["valid_from"], values)


def classify(row, values, original):
    if original is None:
        row["outcome"] = "accepted"
        return
    ordinal, revision, previous = original
    row.update(outcome="duplicate" if previous == values else "conflict",
               related_ordinal=ordinal, related_valid_from=revision, related_outcome="accepted")


def relationship(schema, row, original):
    left = canonical(schema, row.fields)
    right = canonical(schema, original)
    return dict(related_ordinal=row.related_ordinal, related_valid_from=row.related_valid_from,
                reason="EXACT_MATCH" if row.outcome == "duplicate" else "KEY_CONFLICT",
                differences=[i for i, (a, b) in enumerate(zip(left, right, strict=True)) if a != b])
