"""Version-bound suggestions, transactional repair batches and compensating revisions."""
from collections import Counter
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request
from pydantic import Field, model_validator
import sqlalchemy as sa
from starlette.concurrency import run_in_threadpool

from .corrections import Change, body, fail, match_rows, publish, revise_stats, stats
from .csv_input import MAX_RECORD, settings_digest
from .database import corrections, findings, versions
from .imports import completed, confirmed, definition, owner
from .json_input import UNSAFE
from .recommendations import LIMIT, proposal
from .validation import Strict, Validator

router = APIRouter(prefix="/imports/{import_id}/repairs", tags=["Repairs"])
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Pick(Change):
    ordinal: int = Field(ge=1, le=10000)
    token: Digest


class Selection(Strict):
    revision: int = Field(ge=1, le=101)
    edits: list[Pick] = Field(default_factory=list, max_length=LIMIT)
    reverse: int | None = Field(None, ge=2, le=101)

    @model_validator(mode="after")
    def distinct(self):
        if bool(self.edits) == bool(self.reverse) or len({e.ordinal for e in self.edits}) != len(self.edits):
            raise ValueError("Choose a receipt or distinct rows.")
        return self


class Approval(Selection):
    preview_digest: Digest


def load(request, db, ident, revision):
    workspace, item, query = completed(request, db, ident)
    if not item.reconciled:
        fail("This import predates reconciliation and is read-only.")
    if revision != item.revision:
        fail("The import changed. Reload before reviewing repairs.")
    return workspace, item, query, Validator(confirmed(definition(db, workspace, ident), item))


@router.get("")
def recommendations(request: Request, import_id: UUID, revision: int = Query(ge=1, le=101),
                    offset: int = Query(0, ge=0, le=10000),
                    ordinal: int | None = Query(None, ge=1, le=10000)):
    """Review one page of unresolved records. Preview checks the selected set together."""
    with request.app.state.session() as db:
        _, item, query, validator = load(request, db, import_id, revision)
        unresolved = query.where(versions.c.outcome.in_(("invalid", "conflict")))
        if ordinal is not None:
            if offset:
                raise HTTPException(422)
            unresolved = unresolved.where(versions.c.ordinal == ordinal)
        page = db.execute(unresolved.offset(offset).limit(LIMIT)).mappings().all()
    return dict(revision=revision, total=len(page) if ordinal is not None else item.rejected+item.conflicts, limit=LIMIT,
                items=[proposal(item, row, validator, request.app.state.bean_demo) for row in page])


def members(receipt):
    return receipt.members or {str(receipt.ordinal): [receipt.previous_from, "manual"]}


def receipt_at(db, workspace, ident, revision):
    receipt = db.execute(sa.select(corrections).where(
        corrections.c.workspace_id == workspace, corrections.c.import_id == ident,
        corrections.c.revision == revision)).mappings().first()
    if not receipt:
        raise HTTPException(404)
    return receipt


def stored_rows(db, workspace, ident, starts):
    query = sa.select(versions).where(
        versions.c.workspace_id == workspace, versions.c.import_id == ident,
        sa.tuple_(versions.c.ordinal, versions.c.valid_from).in_(list(starts.items())))
    return {r.ordinal: r for r in db.execute(query).mappings()}


def reversal(db, workspace, item, query, revision):
    previous = receipt_at(db, workspace, item.id, revision)
    if previous.reverses or db.scalar(sa.select(corrections.c.revision).where(
            corrections.c.import_id == item.id, corrections.c.reverses == revision)):
        fail("This revision is a reversal or has already been reversed.")
    starts = {int(n): start for n, (start, _) in members(previous).items()}
    # Only dependent rows removed by this same reversal can safely disappear.
    dependent = db.scalar(query.with_only_columns(versions.c.ordinal).where(
        versions.c.related_valid_from == revision, versions.c.ordinal.not_in(starts)).limit(1))
    if dependent:
        fail(f"Record #{dependent} still references an acceptance from revision {revision}. "
             "Resolve that dependency before reversal.")
    return stored_rows(db, workspace, item.id, starts)


def replacement(old, item, validator, edit, demo):
    if old.outcome != "invalid" or len(old.fields) != len(item.columns):
        fail(f"Record #{old.ordinal} is not eligible. Review the selection again.")
    expected = proposal(item, old, validator, demo)
    if expected.get("token") != edit.token or expected["column"] != edit.column:
        fail(f"The recommendation for #{old.ordinal} has changed. Reload the import.")
    fields = old.fields.copy()
    fields[edit.column] = edit.value
    if (fields == old.fields or UNSAFE.search(edit.value) or
            sum(map(len, fields))+len(fields)-1 > MAX_RECORD):
        fail(f"Check the replacement for #{old.ordinal}. Enter a different, supported value.", 422)
    types = old.value_types.copy() if old.value_types else None
    if types:
        types[edit.column] = "replacement"
    return fields, types, expected["method"] if edit.value == expected["value"] else "modified"


def totals(values, profile):
    return dict(accepted=values["processed"]-values["duplicates"]-values["conflicts"],
                invalid=values["rejected"], duplicate=values["duplicates"], conflict=values["conflicts"],
                findings=sum(profile["counts"].values()))


def delta(old, row, method):
    return dict(ordinal=old.ordinal, previous=old.outcome, outcome=row["outcome"], method=method,
                related_ordinal=row["related_ordinal"], related_valid_from=row["related_valid_from"],
                changes=[dict(column=i, before=a, after=b) for i, (a, b) in
                         enumerate(zip(old.fields, row["fields"], strict=True)) if a != b])


def plan(db, workspace, item, query, validator, selection, demo):
    if item.revision >= 101:
        fail("No remaining history capacity. Each approval or reversal uses one revision.")
    source = selection.reverse
    edits = {e.ordinal: e for e in selection.edits}
    restore = reversal(db, workspace, item, query, source) if source else {}
    ids = list(restore or edits)
    old = db.execute(query.where(versions.c.ordinal.in_(ids))).mappings().all()
    if len(old) != len(ids) or not old:
        fail("The selected records are unavailable. Reload and review again.")
    rows, manifest = [], {}
    for v in old:
        if source:
            if v.valid_from != source:
                fail(f"Record #{v.ordinal} changed after revision {source}. Reversal would overwrite a later edit.")
            prior = restore[v.ordinal]
            fields, types, method = prior.fields, prior.value_types, "reversal"
        else:
            fields, types, method = replacement(v, item, validator, edits[v.ordinal], demo)
        manifest[str(v.ordinal)] = [v.valid_from, method]
        row = dict(workspace_id=workspace, import_id=item.id, ordinal=v.ordinal,
                   valid_from=item.revision+1, fields=fields, empty_cells=fields.count(""))
        if types:
            row["value_types"] = types
        rows.append(row)
    # Limit the total revised payload as well as the request and record count.
    if not source and sum(len(f.encode()) for row in rows for f in row["fields"]) > 524288:
        fail("Selected rows exceed 512 KiB. Preview smaller groups.", 422)
    _, prior = validator.group([dict(r) for r in old])
    issues, current = validator.group(rows)
    match_rows(db, validator.config, workspace, item, old, rows, reversing=bool(source))
    if source:
        for row in rows:
            saved = restore[row["ordinal"]]
            if any(saved[k] != row[k] for k in ("outcome", "related_ordinal", "related_valid_from")):
                fail("A previous reference is no longer active. Restoring this group would change its meaning.")
    updates = revise_stats(item, Counter(r.outcome for r in old), Counter(r["outcome"] for r in rows), prior, current)
    keys = {r["ordinal"]: r["keys"] for r in issues}
    details = [delta(v, r, manifest[str(v.ordinal)][1]) | {"issues": keys.get(v.ordinal, [])}
               for v, r in zip(old, rows, strict=True)]
    view = dict(revision=item.revision, reverse=source, items=details, before=totals(stats(item), item.saved_profile),
                after=totals(updates, updates["profile"]),
                rules={k: validator.rules[k]["message"] for k in current["counts"]})
    view["preview_digest"] = settings_digest([str(workspace), str(item.id), item.config_digest, manifest, view])
    return view, manifest, rows, issues, updates


def review(request, ident, selection):
    with request.app.state.session() as db:
        return plan(db, *load(request, db, ident, selection.revision), selection, request.app.state.bean_demo)[0]


def approve(request, ident, approval, key):
    signature = settings_digest(["repairs-v1", str(ident), approval.model_dump()])
    with request.app.state.session.begin() as db:
        workspace = owner(request, db, lock=True)
        receipt = db.execute(sa.select(corrections).where(
            corrections.c.workspace_id == workspace, corrections.c.request_key == key)).mappings().first()
        if receipt:
            if receipt.request_digest != signature:
                fail("Approval key already used for another operation.")
            return dict(revision=receipt.revision, count=len(members(receipt)), reverses=receipt.reverses)
        _, item, query, validator = load(request, db, ident, approval.revision)
        view, manifest, rows, issues, updates = plan(
            db, workspace, item, query, validator, approval, request.app.state.bean_demo)
        if approval.preview_digest != view["preview_digest"]:
            fail("The reviewed preview differs. Preview again before approving.")
        first = rows[0]["ordinal"]
        db.execute(corrections.insert().values(
            workspace_id=workspace, import_id=item.id, revision=item.revision+1, ordinal=first,
            previous_from=manifest[str(first)][0], request_key=key, request_digest=signature,
            members=manifest, reverses=approval.reverse, previous_stats=stats(item)))
        db.execute(versions.insert(), rows)
        if issues:
            db.execute(findings.insert(), issues)
        publish(db, workspace, item, updates)
        return dict(revision=item.revision+1, count=len(rows), reverses=approval.reverse)


@router.post("/preview")
async def preview(request: Request, import_id: UUID):
    return await run_in_threadpool(review, request, import_id, await body(request, Selection))


@router.post("/approve")
async def apply(request: Request, import_id: UUID, idempotency_key: Annotated[UUID, Header()]):
    return await run_in_threadpool(approve, request, import_id, await body(request, Approval), idempotency_key)


@router.get("/history/{revision}")
def audit(request: Request, import_id: UUID, revision: int):
    with request.app.state.session() as db:
        workspace, item, _ = completed(request, db, import_id)
        if not 2 <= revision <= item.revision:
            raise HTTPException(404)
        receipt = receipt_at(db, workspace, import_id, revision)
        group = members(receipt)
        starts = {int(n): start for n, (start, _) in group.items()}
        old = stored_rows(db, workspace, import_id, starts)
        new = stored_rows(db, workspace, import_id, dict.fromkeys(starts, revision))
        return [delta(old[n], new[n], group[str(n)][1]) for n in sorted(starts)]
