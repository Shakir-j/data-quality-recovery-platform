"""Shared reconciliation and publication for manual edits and reviewed repairs."""
from collections import Counter
from copy import deepcopy
import asyncio
import json
import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request
from pydantic import Field, ValidationError
import sqlalchemy as sa
from starlette.concurrency import run_in_threadpool

from .csv_input import MAX_FIELD, MAX_RECORD, settings_digest
from .database import analysis, corrections, findings, jobs, versions, workspaces
from .imports import accepts, authorize, completed, confirmed, definition, effective, owner, unique_keys
from .reconciliation import canonical, classify, fingerprint, identity, relationship
from .validation import Index, Strict, Validator

router = APIRouter(prefix="/imports/{import_id}/corrections", tags=["Corrections"])


class Change(Strict):
    column: Index
    value: str = Field(max_length=MAX_FIELD)


class Proposal(Strict):
    revision: int = Field(ge=1, le=101)
    ordinal: int = Field(ge=1, le=10000)
    changes: list[Change] = Field(min_length=1, max_length=64)


class Approval(Proposal):
    preview_digest: str = Field(pattern=r"^[a-f0-9]{64}$")


def fail(message, status=409):
    raise HTTPException(status, detail={"correction": message})


async def body(request, model):
    await run_in_threadpool(authorize, request, None)
    if not accepts(request, "application/json"):
        raise HTTPException(415, detail="JSON_REQUIRED")
    data = bytearray()
    try:
        async with asyncio.timeout(10):
            async for part in request.stream():
                if len(data) + len(part) > 131072:
                    raise HTTPException(413, detail="EDIT_TOO_LARGE")
                data.extend(part)
        return model.model_validate(json.loads(data.decode("utf-8"), object_pairs_hook=unique_keys))
    except TimeoutError:
        raise HTTPException(408) from None
    except (ValidationError, ValueError, RecursionError):
        if model not in (Proposal, Approval):
            fail("Choose distinct suggested records on one page or a single revision to reverse.", 422)
        fail("Use distinct column indices and text values up to 4,096 characters.", 422)


def match_rows(db, schema, workspace, item, old_rows, rows, *, reversing=False):
    """Resolve effective anchors once, then admit proposed rows in ordinal order."""
    def typed_key(fields):
        return identity(schema, canonical(schema, fields))

    previous = {old.ordinal: typed_key(old.fields) for old in old_rows
                if old.outcome in ("conflict", "duplicate")}
    wanted = set(previous.values())
    pending = []
    for row in rows:
        row.update(match_hash=None, related_ordinal=None, related_valid_from=None, related_outcome=None)
        if row["outcome"] != "invalid":
            values = canonical(schema, row["fields"])
            key = identity(schema, values)
            row["match_hash"] = fingerprint(key)
            pending.append((row, key, values))
            wanted.add(key)

    anchors = {}
    if wanted:
        query = effective(workspace, item).where(
            versions.c.outcome == sa.literal_column("'accepted'"),
            versions.c.match_hash.in_([fingerprint(key) for key in wanted])
        ).execution_options(yield_per=250)
        with db.execute(query) as candidates:
            for anchor in candidates.mappings():
                values = canonical(schema, anchor.fields)
                key = identity(schema, values)
                if key in wanted:
                    anchors[key] = (anchor.ordinal, anchor.valid_from, values, anchor.fields)
    for old in old_rows:
        if old.ordinal in previous and anchors.get(previous[old.ordinal], ())[:2] != (
                old.related_ordinal, old.related_valid_from):
            fail("The previous reference could not be verified.")
    if reversing:
        for old in old_rows:
            if old.outcome == "accepted":
                anchors.pop(typed_key(old.fields), None)
    references = {}
    for row, key, values in pending:
        anchor = anchors.get(key)
        classify(row, values, anchor[:3] if anchor else None)
        if anchor:
            references[row["ordinal"]] = anchor[3]
        else:
            anchors[key] = (row["ordinal"], row["valid_from"], values, row["fields"])
    return references


def stats(item):
    return {k: getattr(item, k) for k in ("processed", "rejected", "duplicates", "conflicts", "saved_profile")}


def revise_stats(item, old, new, prior, current):
    result = deepcopy(stats(item))
    profile = result.pop("saved_profile")
    for metric in ("missing", "invalid_by_column"):
        profile[metric] = [v - a + b for v, a, b in zip(profile[metric], prior[metric], current[metric], strict=True)]
    for key in prior["counts"].keys() | current["counts"].keys():
        n = profile["counts"].get(key, 0) - prior["counts"].get(key, 0) + current["counts"].get(key, 0)
        if n:
            profile["counts"][key] = n
        else:
            profile["counts"].pop(key, None)
    for name, label in (("rejected", "invalid"), ("duplicates", "duplicate"), ("conflicts", "conflict")):
        result[name] += new[label] - old[label]
    return result | dict(processed=item.total-result["rejected"], profile=profile, revision=item.revision+1)


def plan(db, workspace, item, query, proposal):
    if not item.reconciled:
        fail("This historical processing mode is read-only.")
    if proposal.revision != item.revision:
        fail("A newer revision exists. Reload this import before editing.")
    if item.revision >= 101:
        fail("The limit of 100 corrections for this import has been reached.")
    old = db.execute(query.where(versions.c.ordinal == proposal.ordinal)).mappings().first()
    if not old:
        raise HTTPException(404)
    if old.outcome not in ("conflict", "invalid") or len(old.fields) != len(item.columns):
        fail("Only full-width invalid or conflicting records can be corrected.")
    fields = old.fields.copy()
    changed = set()
    for edit in proposal.changes:
        i, value = edit.column, edit.value
        if (i >= len(fields) or i in changed or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", value)):
            fail("Check selected columns and remove unsupported control characters.", 422)
        changed.add(i)
        fields[i] = value
    if fields == old.fields or sum(map(len, fields)) + len(fields) - 1 > MAX_RECORD:
        fail("Change at least one field and keep the row within 32,768 characters.", 422)
    schema = confirmed(definition(db, workspace, item.id), item)
    validator = Validator(schema)
    row = dict(workspace_id=workspace, import_id=item.id, ordinal=old.ordinal,
               valid_from=item.revision+1, fields=fields, empty_cells=fields.count(""))
    if old.value_types:
        row["value_types"] = ["replacement" if fields[i] != old.fields[i] else kind
                              for i, kind in enumerate(old.value_types)]
    _, prior = validator.group([dict(old)])
    issues, current = validator.group([row])
    anchor = match_rows(db, schema, workspace, item, [old], [row]).get(old.ordinal)
    updates = revise_stats(item, Counter([old.outcome]), Counter([row["outcome"]]), prior, current)
    preview = dict(revision=item.revision, ordinal=old.ordinal, before=old.fields, after=fields,
                   previous=old.outcome, outcome=row["outcome"],
                   issues={key: validator.rules[key] for key in current["counts"]})
    if anchor is not None:
        from types import SimpleNamespace
        preview.update(relationship(schema, SimpleNamespace(**row), anchor), original=anchor)
    preview["preview_digest"] = settings_digest([str(item.id), item.config_digest, preview])
    return preview, old, row, issues, updates


def preview_change(request, import_id, proposal):
    with request.app.state.session() as db:
        workspace, item, query = completed(request, db, import_id)
        return plan(db, workspace, item, query, proposal)[0]


def approve_change(request, import_id, approval, key):
    signature = settings_digest([str(import_id), approval.model_dump()])
    with request.app.state.session.begin() as db:
        workspace = owner(request, db, lock=True)
        receipt = db.execute(sa.select(corrections.c.revision, corrections.c.ordinal, corrections.c.request_digest).where(
            corrections.c.workspace_id == workspace, corrections.c.request_key == key)).mappings().first()
        if receipt:
            if receipt.request_digest != signature:
                fail("This approval key was already used for a different request.")
            return {"revision": receipt.revision, "ordinal": receipt.ordinal}
        workspace, item, query = completed(request, db, import_id)
        preview, old, row, issues, updates = plan(db, workspace, item, query, approval)
        if approval.preview_digest != preview["preview_digest"]:
            fail("The preview no longer matches. Review your changes again.")
        db.execute(corrections.insert().values(
            workspace_id=workspace, import_id=item.id, revision=row["valid_from"], ordinal=old.ordinal,
            previous_from=old.valid_from, request_key=key, request_digest=signature, previous_stats=stats(item)))
        db.execute(versions.insert().values(**row))
        if issues:
            db.execute(findings.insert(), issues)
        publish(db, workspace, item, updates)
        return {"revision": row["valid_from"], "ordinal": old.ordinal}


def publish(db, workspace, item, updates):
    live = sa.exists().where(workspaces.c.id == workspace, workspaces.c.status == "active",
                             workspaces.c.expires_at > sa.func.clock_timestamp())
    result = db.execute(jobs.update().where(
        jobs.c.import_id == item.id, jobs.c.workspace_id == workspace, jobs.c.status == "completed",
        jobs.c.revision == item.revision, jobs.c.config_digest == item.config_digest, live
    ).values(**updates))
    if result.rowcount != 1:
        fail("Workspace or revision changed. Reload before correcting.")
    db.execute(analysis.update().where(
        analysis.c.workspace_id == workspace, analysis.c.import_id == item.id,
        analysis.c.revision == item.revision, analysis.c.status.in_(("queued", "running", "retry"))
    ).values(status="cancelled", updated_at=sa.func.clock_timestamp()))


def contract(model):
    schema = model.model_json_schema()
    schema["properties"]["changes"]["items"] = schema.pop("$defs")["Change"]
    return {"requestBody": {"required": True, "content": {"application/json": {"schema": schema}}}}


@router.post("/preview", openapi_extra=contract(Proposal))
async def preview(request: Request, import_id: UUID):
    """Check a proposed edit without saving it. Use zero-based columns and one-based ordinals."""
    return await run_in_threadpool(preview_change, request, import_id, await body(request, Proposal))


@router.post("/approve", openapi_extra=contract(Approval))
async def approve(request: Request, import_id: UUID, idempotency_key: Annotated[UUID, Header()]):
    """Confirm the reviewed proposal with its preview_digest. Retry unchanged with the same UUID."""
    return await run_in_threadpool(approve_change, request, import_id, await body(request, Approval), idempotency_key)


@router.get("")
def history(request: Request, import_id: UUID, revision: int | None = Query(None, ge=1, le=101)):
    """Read approved changes up to this revision, newest first."""
    with request.app.state.session() as db:
        workspace, item, _ = completed(request, db, import_id, revision)
        before, after = versions.alias("before"), versions.alias("after")
        query = sa.select(corrections.c.ordinal, corrections.c.revision, corrections.c.approved_at,
                          corrections.c.members, corrections.c.reverses,
                          before.c.fields.label("before"), after.c.fields.label("after"),
                          before.c.outcome.label("previous"), after.c.outcome,
                          after.c.related_ordinal).select_from(corrections)
        for table, start in ((before, corrections.c.previous_from), (after, corrections.c.revision)):
            query = query.join(table, sa.and_(table.c.import_id == corrections.c.import_id,
                                              table.c.ordinal == corrections.c.ordinal, table.c.valid_from == start))
        records = db.execute(query.where(
            corrections.c.workspace_id == workspace, corrections.c.import_id == item.id,
            corrections.c.revision <= item.revision).order_by(corrections.c.revision.desc())).mappings().all()
        undone = {r.reverses: r.revision for r in records if r.reverses}
        result = []
        for record in records:
            entry = dict(record)
            members = entry.pop("members") or {str(record.ordinal): [None, "manual"]}
            methods = {method for _, method in members.values()}
            if len(members) > 1:
                entry = {key: entry[key] for key in ("revision", "approved_at", "reverses")}
            result.append(dict(entry, count=len(members), reversed_by=undone.get(record.revision),
                               method=methods.pop() if len(methods) == 1 else "mixed"))
        return result
