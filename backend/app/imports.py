"""Workspace-scoped CSV drafts, processing and completed results."""
import asyncio
import csv
import json
from typing import Literal
from datetime import datetime
from io import BytesIO, TextIOWrapper
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import BaseModel, Field, ValidationError, model_validator
import sqlalchemy as sa
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from . import drift, json_input, operations
from .database import analysis, datasets, links, templates
from .csv_input import (CHUNK, MAX_BYTES, SETTINGS, InvalidCSV, check_name, digest,
                        inspect_csv, settings_digest, spreadsheet_cell)
from .database import chunks, configs, corrections, findings, imports, jobs, receipts, versions, workspaces
from .sessions import identity
from .job_state import MAX_ATTEMPTS, stale
from .reconciliation import relationship
from .validation import RECONCILIATION, Schema, Strict, VALIDATION, Validator, infer

router = APIRouter(prefix="/imports", tags=["Imports"])
MAX_IMPORTS = 20
UPLOAD_SETTINGS = RECONCILIATION
CONFIGURABLE = (VALIDATION["processor"], RECONCILIATION["processor"])


class Summary(BaseModel):
    id: UUID
    filename: str
    created_at: datetime
    byte_count: int
    total: int
    status: str
    checkpoint: int
    processed: int
    rejected: int
    attempt: int
    error: str | None


class Detail(Summary):
    parser: str
    revision: int = 1
    saved_profile: dict | None = Field(default=None, exclude=True)
    attempt_limit: int = MAX_ATTEMPTS
    columns: list[str]
    preview: list[list[str]]
    fingerprint: str
    processor: str
    config_digest: str | None
    duplicates: int
    conflicts: int

    @property
    def reconciled(self):
        return self.processor == RECONCILIATION["processor"]

    def counts(self):
        if self.reconciled:
            return {"accepted": self.processed - self.duplicates - self.conflicts,
                    "duplicate": self.duplicates, "conflict": self.conflicts, "invalid": self.rejected}
        if self.config_digest:
            return {"valid": self.processed, "invalid": self.rejected}
        return {"processed": self.processed, "wrong_width": self.rejected}

class HistoryItem(Summary):
    completed_at: datetime | None
    finding_count: int | None
    processor: str
    duplicates: int
    conflicts: int
    revision: int
    analysis_status: str | None
    flagged: int | None
    insufficient: bool


class History(BaseModel):
    service: operations.Service | None = None
    items: list[HistoryItem]
    total: int


class Record(BaseModel):
    ordinal: int
    fields: list[str]
    outcome: str
    empty_cells: int
    value_types: list[str] | None = None
    related_ordinal: int | None = None
    related_valid_from: int | None = None


class Results(BaseModel):
    items: list[Record]
    total: int


def owner(request, db, lock=False, expected=None):
    cookie = request.app.state.settings.cookie
    query = sa.select(workspaces.c.id).where(identity(request.cookies.get(cookie)))
    workspace = db.scalar(query.with_for_update(read=not lock, key_share=not lock))
    if workspace is None:
        raise HTTPException(401)
    if expected is not None and workspace != expected:
        raise HTTPException(412)
    return workspace


def select_imports(workspace, detailed=False):
    columns = [imports.c.id, imports.c.filename, imports.c.created_at, imports.c.byte_count,
               imports.c.total, jobs.c.error,
               sa.case((stale(), "interrupted"), else_=sa.func.coalesce(jobs.c.status, "preview"))
               .label("status")]
    columns += [sa.func.coalesce(jobs.c[key], 0).label(key)
                for key in ("checkpoint", "processed", "rejected", "attempt")]
    if detailed:
        columns.extend([sa.func.coalesce(jobs.c[k], 0).label(k) for k in ("duplicates", "conflicts")])
        columns.extend([sa.func.coalesce(jobs.c.revision, 1).label("revision"),
                        jobs.c.profile.label("saved_profile"), imports.c.columns, imports.c.preview, imports.c.fingerprint,
                        imports.c.settings["parser"].as_string().label("parser"),
                        imports.c.settings["processor"].as_string().label("processor"), jobs.c.config_digest])
    source = imports.outerjoin(jobs)
    if not detailed:
        source = source.outerjoin(analysis, sa.and_(
            analysis.c.import_id == jobs.c.import_id, analysis.c.revision == jobs.c.revision))
        columns.extend([imports.c.settings["processor"].as_string().label("processor"),
                        sa.func.coalesce(jobs.c.duplicates, 0).label("duplicates"),
                        sa.func.coalesce(jobs.c.conflicts, 0).label("conflicts"),
                        sa.func.coalesce(jobs.c.revision, 1).label("revision"),
                        sa.case((jobs.c.status == "completed", jobs.c.updated_at)).label("completed_at"),
                        sa.case((jobs.c.status == "completed", sa.literal_column(
                            "(SELECT coalesce(sum(value::int),0) FROM json_each_text(jobs.profile->'counts'))"
                        ))).label("finding_count"),
                        analysis.c.status.label("analysis_status"), analysis.c.flagged,
                        analysis.c.report["reason"].as_string().is_not(None).label("insufficient")])
    return (sa.select(*columns).select_from(source)
            .where(imports.c.workspace_id == workspace))


def lookup(db, workspace, import_id):
    row = db.execute(select_imports(workspace, True).where(imports.c.id == import_id)).mappings().first()
    if not row:
        raise HTTPException(404)
    return Detail.model_validate(row)


def authorize(request, workspace_id):
    with request.app.state.session() as db:
        return owner(request, db, expected=workspace_id)


def replay(db, workspace, key, request_hash):
    receipt = db.execute(sa.select(receipts).where(
        receipts.c.workspace_id == workspace, receipts.c.operation == "upload",
        receipts.c.key == key)).mappings().first()
    if receipt is None:
        return None
    if receipt.request_digest != request_hash:
        raise HTTPException(409)
    return lookup(db, workspace, receipt.import_id)


def store(request, data, filename, key, expected, as_json=False, dataset_id=None):
    fingerprint = digest(data)
    scope = f"{dataset_id}:" if dataset_id else ""
    request_hash = digest((scope + fingerprint + ":" + filename).encode())
    with request.app.state.session() as db:
        owner(request, db, expected=expected)
        if existing := replay(db, expected, key, request_hash):
            return existing, False

    # Parse outside the transaction. Another request may win while we parse.
    settings = json_input.SETTINGS if as_json else UPLOAD_SETTINGS
    columns, preview, total = json_input.inspect(data) if as_json else inspect_csv(data)
    with request.app.state.session.begin() as db:
        workspace = owner(request, db, lock=True, expected=expected)
        if existing := replay(db, workspace, key, request_hash):
            return existing, False
        count, size = db.execute(sa.select(sa.func.count(), sa.func.sum(imports.c.byte_count))
                                 .where(imports.c.workspace_id == workspace)).one()
        if count >= MAX_IMPORTS or (size or 0) + len(data) > 16 * 1024 * 1024:
            raise HTTPException(429)
        if request.app.state.settings.production:
            db.execute(sa.text("SELECT pg_advisory_xact_lock(48219078)"))
            reserved = db.scalar(sa.select(sa.func.sum(imports.c.total))) or 0
            if (reserved + total > 200_000
                    or db.scalar(sa.text("SELECT pg_database_size(current_database())")) >= 600_000_000):
                raise HTTPException(429, "DEMO_BUSY")
        import_id = uuid4()
        if dataset_id and not db.scalar(sa.select(datasets.c.id).where(
                datasets.c.id == dataset_id, datasets.c.workspace_id == workspace)):
            raise HTTPException(404)
        db.execute(imports.insert().values(
            # Linked deliveries are ordered at insertion under the workspace lock.
            # Independent imports keep the original transaction clock and UUID tie-break.
            created_at=sa.func.clock_timestamp() if dataset_id else sa.func.now(),
            id=import_id, workspace_id=workspace, filename=filename, byte_count=len(data),
            fingerprint=fingerprint, total=total, columns=columns, preview=preview,
            settings=settings, settings_digest=settings_digest(settings)))
        if dataset_id:
            db.execute(links.insert().values(workspace_id=workspace, import_id=import_id, dataset_id=dataset_id))
        db.execute(chunks.insert(), [
            dict(workspace_id=workspace, import_id=import_id, sequence=i // CHUNK,
                 payload=data[i:i + CHUNK]) for i in range(0, len(data), CHUNK)])
        db.execute(receipts.insert().values(workspace_id=workspace, operation="upload",
                                            key=key, request_digest=request_hash, import_id=import_id))
        return lookup(db, workspace, import_id), True


@router.post("", status_code=201, responses={200: {"model": Detail}},
             openapi_extra={"requestBody": {"required": True, "content": {
                 "text/csv": {"schema": {"type": "string", "format": "binary"}}}}})
async def upload(request: Request, response: Response, filename: str,
                 idempotency_key: Annotated[UUID, Header()], workspace_id: UUID | None = None,
                 dataset_id: UUID | None = None) -> Detail:
    """Send raw UTF-8 bytes. Retry with the same UUID and filename. A new UUID creates a new draft."""
    return await receive(request, response, filename, idempotency_key, workspace_id, False, dataset_id)


FLAT = {"type": "object", "minProperties": 1, "maxProperties": 64, "additionalProperties": {
    "type": ["string", "number", "boolean", "null"]}}


@router.post("/json", status_code=201, responses={200: {"model": Detail}},
             openapi_extra={"requestBody": {"required": True, "content": {"application/json": {
                 "schema": {"oneOf": [FLAT, {"type": "array", "minItems": 1, "maxItems": 10000,
                                              "items": {**FLAT, "minProperties": 0}}]},
                 "examples": {"single": {"value": {"id": "001", "amount": 10, "paid": True}},
                              "batch": {"value": [{"id": "001", "amount": "10.00"},
                                                  {"id": "002", "amount": None}]}}}}}})
async def upload_json(request: Request, response: Response, idempotency_key: Annotated[UUID, Header()],
                      filename: str = "records.json", workspace_id: UUID | None = None,
                      dataset_id: UUID | None = None) -> Detail:
    """Send one flat object or a bounded array. The first object defines columns in order.
    Use the workspace session cookie, configured Origin and X-DQP-Request: 1 on mutations.
    Retry the original bytes and filename with the same Idempotency-Key. Then PUT /{id}/schema,
    POST /{id}/start with config_digest and poll GET /{id}. See README for an example.
    """
    return await receive(request, response, filename, idempotency_key, workspace_id, True, dataset_id)


async def receive(request, response, filename, idempotency_key, workspace_id, as_json, dataset_id):
    workspace = await run_in_threadpool(authorize, request, workspace_id)
    check_name(filename, ".json" if as_json else ".csv")
    media = "application/json" if as_json else "text/csv"
    if not accepts(request, media):
        raise HTTPException(415)
    length = request.headers.get("content-length")
    if length is not None and (not length.isdecimal() or len(length) > 10 or int(length) > MAX_BYTES):
        raise HTTPException(413)
    slots = request.app.state.uploads
    if slots.locked():
        raise HTTPException(503, detail="UPLOAD_BUSY")
    async with slots:
        data = bytearray()
        try:
            async with asyncio.timeout(30):
                async for part in request.stream():
                    if len(data) + len(part) > MAX_BYTES:
                        raise HTTPException(413)
                    data.extend(part)
        except TimeoutError:
            raise HTTPException(408) from None
        detail, created = await run_in_threadpool(store, request, bytes(data), filename,
                                                   idempotency_key, workspace, as_json, dataset_id)
    response.status_code = 201 if created else 200
    return detail


Offset = Annotated[int, Query(ge=0, le=10000)]
Limit = Annotated[int, Query(ge=1, le=50)]


@router.get("", response_model_exclude_unset=True)
def history(request: Request, offset: Offset = 0, limit: Limit = 10,
            workspace_id: UUID | None = None, completed_only: bool = False,
            recovery_only: bool = False, service: bool = False) -> History:
    with request.app.state.session() as db:
        workspace = owner(request, db, expected=workspace_id)
        query = select_imports(workspace).order_by(imports.c.created_at.desc(), imports.c.id.desc())
        if completed_only:
            query = query.where(jobs.c.status == "completed")
        if recovery_only:
            query = query.where(sa.or_(stale(), jobs.c.status.in_(("interrupted", "failed")),
                                       jobs.c.attempt > 1, jobs.c.rejected > 0,
                                       jobs.c.revision > 1, jobs.c.conflicts > 0))
        # MAX_IMPORTS bounds the inventory. A single snapshot avoids count/page races.
        runner = getattr(request.app.state, "runner", None)
        if service and runner is None:
            query = query.add_columns(operations.signal_state().label("worker_state"))
        rows = list(db.execute(query).mappings())
        extra = {}
        if service and runner is not None:
            extra["service"] = runner.status()
        elif service:
            extra["service"] = (operations.Service(worker=rows[0]["worker_state"] or "unavailable")
                                if rows else operations.status(db))
        return History(items=rows[offset:offset+limit], total=len(rows), **extra)


@router.get("/{import_id}")
def details(request: Request, import_id: UUID) -> Detail:
    """Preview, metadata, current state and durable processing counts."""
    with request.app.state.session() as db:
        return lookup(db, owner(request, db), import_id)


class Update(Strict):
    config_digest: str | None = Field(pattern=r"^[0-9a-f]{64}$")
    config: Schema

    @model_validator(mode="after")
    def check_draft(self):
        self.config.check_draft()
        return self


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate key")
    return result


def definition(db, workspace, import_id):
    return db.execute(sa.select(configs.c.definition, configs.c.config_digest).where(
        configs.c.workspace_id == workspace, configs.c.import_id == import_id)).first()


def confirmed(row, item):
    if not row or row.config_digest != item.config_digest:
        raise HTTPException(409)
    config = Schema.model_validate(row.definition)
    if item.reconciled != (config.business_key is not None):
        raise HTTPException(409)
    if json_input.config_digest(config, item.parser) != item.config_digest or [c.name for c in config.columns] != item.columns:
        raise HTTPException(409)
    return config


@router.get("/{import_id}/schema")
def schema_review(request: Request, import_id: UUID):
    """Bounded suggestions for drafts and the current or frozen configuration."""
    with request.app.state.session() as db:
        workspace = owner(request, db)
        item = lookup(db, workspace, import_id)
        if item.processor not in CONFIGURABLE:
            raise HTTPException(409)
        row = definition(db, workspace, import_id)
        frozen = item.status != "preview"
        result = dict(reconciliation=item.reconciled, config=row.definition if row else None,
                      config_digest=row.config_digest if row else None, frozen=frozen)
        dataset = db.execute(sa.select(links.c.dataset_id, datasets.c.name).select_from(
            links.join(datasets)).where(links.c.import_id == import_id, links.c.workspace_id == workspace)).first()
        if dataset:
            result.update(dataset_id=dataset.dataset_id, dataset_name=dataset.name)
        if item.reconciled and not frozen:
            # Only compatible labels and digests. Copying still requires an explicit preview.
            matches = []
            for template in db.execute(sa.select(templates.c.name, templates.c.version, templates.c.definition)
                                       .where(templates.c.workspace_id == workspace)
                                       .order_by(templates.c.name, templates.c.version.desc())):
                mapped = drift.remap(Schema.model_validate(template.definition), item.columns)
                if mapped:
                    matches.append(dict(label=f"{template.name} · v{template.version}",
                                        digest=json_input.config_digest(mapped, item.parser)))
            result["compatible"] = matches
        if frozen:
            confirmed(row, item)
            return result
        raw = b"".join(db.scalars(sa.select(chunks.c.payload).where(
            chunks.c.workspace_id == workspace, chunks.c.import_id == item.id).order_by(chunks.c.sequence)))
    if digest(raw) != item.fingerprint:
        raise HTTPException(409)
    return result | (infer(raw, json_input.records) if item.parser == json_input.SETTINGS["parser"] else infer(raw))


def save_schema(request, import_id, data):
    try:
        update = Update.model_validate(json.loads(data.decode("utf-8"), object_pairs_hook=unique_keys))
    except ValidationError as exc:
        issue = exc.errors(include_input=False, include_context=False, include_url=False)[0]
        loc = issue["loc"]
        prefix = f"Column {loc[2] + 1}. " if loc[:2] == ("config", "columns") and len(loc) > 2 else ""
        message = issue["msg"].removeprefix("Value error, ") if issue["type"] == "value_error" else (
            "Check required settings, data types, formats and list limits.")
        raise HTTPException(422, detail={"schema": prefix + message}) from None
    except (ValueError, RecursionError):
        raise HTTPException(422) from None
    config = update.config
    with request.app.state.session.begin() as db:
        workspace = owner(request, db, lock=True)
        item = lookup(db, workspace, import_id)
        if item.processor not in CONFIGURABLE or item.status != "preview":
            raise HTTPException(409)
        if [c.name for c in config.columns] != item.columns:
            raise HTTPException(422, detail={"schema": "Column names and order must match the file."})
        if item.reconciled:
            if config.business_key is None:
                config.business_key = []
        elif config.business_key is not None:
            raise HTTPException(422, detail={"schema": "Identity changes require a new import."})
        fingerprint = json_input.config_digest(config, item.parser)
        current = definition(db, workspace, item.id)
        if update.config_digest != (current.config_digest if current else None):
            raise HTTPException(409)
        values = dict(definition=config.stored(), config_digest=fingerprint)
        if current:
            db.execute(configs.update().where(configs.c.workspace_id == workspace,
                                              configs.c.import_id == item.id).values(**values))
        else:
            db.execute(configs.insert().values(workspace_id=workspace, import_id=item.id, **values))
    return {"config_digest": fingerprint, "config": config.stored()}


@router.put("/{import_id}/schema", openapi_extra={"requestBody": {"required": True, "content": {
    "application/json": {"schema": {"type": "object"}, "example": {"config_digest": None, "config": {
        "business_key": [0], "columns": [{"name": "id", "kind": "string", "required": True},
        {"name": "amount", "kind": "decimal", "minimum": "0", "exclude_min": True, "required": True}]
    }}}}}})
async def configure(request: Request, import_id: UUID):
    """Send JSON with config and config_digest (explicit null on first save). See README."""
    data = await read_config(request)
    return await run_in_threadpool(save_schema, request, import_id, data)


async def read_config(request):
    await run_in_threadpool(authorize, request, None)
    if not accepts(request, "application/json"):
        raise HTTPException(415, detail="JSON_REQUIRED")
    data = bytearray()
    try:
        async with asyncio.timeout(10):
            async for part in request.stream():
                if len(data) + len(part) > 131072:
                    raise HTTPException(413, detail="SCHEMA_TOO_LARGE")
                data.extend(part)
    except TimeoutError:
        raise HTTPException(408) from None
    return data


def accepts(request, media):
    types = request.headers.getlist("content-type")
    return (len(types) == 1 and types[0].split(";")[0].strip().lower() == media
            and request.headers.getlist("content-encoding") in ([], ["identity"]))


@router.post("/{import_id}/start", status_code=202)
def start(request: Request, import_id: UUID, config_digest: str | None = Query(
        None, pattern=r"^[0-9a-f]{64}$")) -> Detail:
    """Freeze the saved digest. Existing structural imports keep their original contract."""
    with request.app.state.session.begin() as db:
        workspace = owner(request, db, lock=True)
        item = lookup(db, workspace, import_id)
        if item.processor in CONFIGURABLE:
            if config_digest is None:
                raise HTTPException(409)
            if item.status == "preview":
                item.config_digest = config_digest
            if item.config_digest != config_digest:
                raise HTTPException(409)
            confirmed(definition(db, workspace, item.id), item)
        elif item.processor != SETTINGS["processor"] or config_digest is not None:
            raise HTTPException(409)
        if item.status == "preview":
            db.execute(jobs.insert().values(workspace_id=workspace, import_id=import_id,
                                            status="queued", config_digest=config_digest))
        if item.status in ("preview", "queued", "interrupted", "running"):
            operations.notify_on_commit(request, db)
        return lookup(db, workspace, import_id)


Revision = Annotated[int | None, Query(ge=1, le=101)]


def effective(workspace, item):
    # Revision one has a unique (import, ordinal, 1) even after corrections.
    if item.revision == 1:
        return sa.select(versions).where(
            versions.c.workspace_id == workspace, versions.c.import_id == item.id,
            versions.c.valid_from == 1).order_by(versions.c.ordinal)
    # Each interval ends at the next version of the same logical ordinal.
    later = versions.alias("later")
    return (sa.select(versions).where(
        versions.c.workspace_id == workspace, versions.c.import_id == item.id,
        versions.c.valid_from <= item.revision,
        ~sa.exists(sa.select(1).select_from(later).where(
            later.c.import_id == versions.c.import_id, later.c.ordinal == versions.c.ordinal,
            later.c.valid_from > versions.c.valid_from, later.c.valid_from <= item.revision
        ).correlate(versions))
    ).order_by(versions.c.ordinal))


def completed(request, db, import_id, revision=None, *, lock=False):
    workspace = owner(request, db, lock=lock)
    item = lookup(db, workspace, import_id)
    if item.status != "completed" or item.checkpoint != item.total:
        raise HTTPException(409)
    if revision is not None and revision != item.revision:
        if revision > item.revision:
            raise HTTPException(409)
        snapshot = db.scalar(sa.select(corrections.c.previous_stats).where(
            corrections.c.workspace_id == workspace, corrections.c.import_id == item.id,
            corrections.c.revision == revision + 1))
        if not snapshot:
            raise HTTPException(409)
        item = item.model_copy(update=snapshot | {"revision": revision})
    return workspace, item, effective(workspace, item)


def issue_query(query, rule=None):
    query = query.join(findings, sa.and_(
        findings.c.import_id == versions.c.import_id, findings.c.workspace_id == versions.c.workspace_id,
        findings.c.ordinal == versions.c.ordinal, findings.c.valid_from == versions.c.valid_from
    )).add_columns(findings.c["keys"].label("issues"))
    if rule:
        query = query.where(findings.c["keys"].op("@>")(sa.cast([rule], sa.ARRAY(sa.Text))))
    return query


def profile(db, workspace, item, schema=None):
    if not item.config_digest:
        raise HTTPException(409)
    data = item.saved_profile
    rules = Validator(schema or confirmed(definition(db, workspace, item.id), item)).rules
    if not data or not data["counts"].keys() <= rules.keys():
        raise HTTPException(409)
    extra = {}
    if item.reconciled:
        extra["revision"] = item.revision
        for name, count in item.counts().items():
            extra[name] = count
            extra[name + "_percent"] = round(100 * count / item.total, 2)
    return {**data, **extra, "rules": {k: rules[k] for k in data["counts"]},
            "total": item.total, "valid": item.processed, "invalid": item.rejected,
            "finding_count": sum(data["counts"].values()),
            "pass_percent": round(100 * item.processed / item.total, 2)}


@router.get("/{import_id}/summary")
def summary(request: Request, import_id: UUID, revision: Revision = None):
    with request.app.state.session() as db:
        workspace, item, _ = completed(request, db, import_id, revision)
        return profile(db, workspace, item)


@router.get("/{import_id}/results", response_model_exclude_none=True)
def results(request: Request, import_id: UUID, revision: Revision = None, offset: Offset = 0, limit: Limit = 25,
            rejected_only: bool = False, outcome: Literal["valid", "invalid", "accepted", "duplicate", "conflict"] | None = None) -> Results:
    with request.app.state.session() as db:
        _, item, query = completed(request, db, import_id, revision)
        counts = item.counts()
        if outcome and (outcome not in counts or rejected_only):
            raise HTTPException(422)
        if rejected_only or outcome:
            category = outcome or ("invalid" if item.config_digest else "wrong_width")
            query = query.where(versions.c.outcome == category)
        total = counts[outcome] if outcome else item.rejected if rejected_only else item.total
        rows = db.execute(query.limit(limit).offset(offset)).mappings()
        return Results(items=list(rows), total=total)


@router.get("/{import_id}/findings")
def issues(request: Request, import_id: UUID, revision: Revision = None, offset: Offset = 0, limit: Limit = 10,
           rule: str | None = Query(None, min_length=1, max_length=32)):
    """Page by affected record. Resolve rule IDs through the summary dictionary."""
    with request.app.state.session() as db:
        workspace, item, query = completed(request, db, import_id, revision)
        stats = profile(db, workspace, item)
        if rule and rule not in stats["counts"]:
            raise HTTPException(422)
        rows = db.execute(issue_query(query, rule).limit(limit).offset(offset)).mappings()
        return {"total": stats["counts"][rule] if rule else item.rejected,
                "items": [dict(ordinal=row.ordinal, fields=row.fields,
                               issues=[rule] if rule else row.issues) for row in rows]}


@router.get("/{import_id}/results/{ordinal}")
def inspect_record(request: Request, import_id: UUID, ordinal: int, revision: Revision = None):
    with request.app.state.session() as db:
        workspace, item, query = completed(request, db, import_id, revision)
        if not 1 <= ordinal <= item.total:
            raise HTTPException(404)
        row = db.execute(query.where(versions.c.ordinal == ordinal)).mappings().one()
        record = Record.model_validate(row).model_dump(exclude_none=True)
        if item.reconciled:
            record.update(revision=item.revision, valid_from=row.valid_from,
                          editable=row.outcome in ("invalid", "conflict") and len(row.fields) == len(item.columns))
            if row.valid_from > 1:
                initial = db.execute(sa.select(versions.c.fields, versions.c.value_types).where(
                    versions.c.workspace_id == workspace, versions.c.import_id == item.id,
                    versions.c.ordinal == ordinal, versions.c.valid_from == 1)).one()
                record["uploaded"] = initial.fields
                if initial.value_types:
                    record["uploaded_types"] = initial.value_types
        if row.outcome == "invalid":
            keys = db.scalar(sa.select(findings.c["keys"]).where(
                findings.c.workspace_id == row.workspace_id, findings.c.import_id == item.id,
                findings.c.ordinal == ordinal, findings.c.valid_from == row.valid_from))
            if not keys:
                raise HTTPException(409)
            rules = profile(db, row.workspace_id, item)["rules"]
            return record | {"issues": {k: rules[k] for k in keys}}
        if row.related_ordinal:
            original = db.scalar(query.with_only_columns(versions.c.fields).where(
                versions.c.ordinal == row.related_ordinal, versions.c.valid_from == row.related_valid_from,
                versions.c.outcome == "accepted"))
            if original is None:
                raise HTTPException(409)
            schema = confirmed(definition(db, workspace, item.id), item)
            record.update(relationship(schema, row, original), original=original)
        return record | {"issues": {}}


def report(db, workspace, item, query):
    stats = profile(db, workspace, item)
    # Append one bounded record at a time. Resolve compact IDs via the shared dictionary.
    header = dict(import_id=str(item.id), config_digest=item.config_digest,
                  columns=item.columns, summary=stats)
    buf = BytesIO()
    buf.write(json.dumps(header, ensure_ascii=False).encode()[:-1] + b',"records":[')
    count = issues = 0
    with db.execute(issue_query(query).execution_options(yield_per=100)) as rows:
        for row in rows:
            if count:
                buf.write(b",")
            entry = dict(ordinal=row.ordinal, fields=row.fields, issues=row.issues)
            if row.value_types:
                entry["value_types"] = row.value_types
            buf.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode())
            count += 1
            issues += len(row.issues)
    if (count, issues) != (item.rejected, stats["finding_count"]):
        raise HTTPException(409)
    buf.write(b"]}")
    return Response(buf.getvalue(), media_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="findings-{item.id}.json"',
        "X-Content-Type-Options": "nosniff"})


def reconciliation_report(db, workspace, item, query):
    schema = confirmed(definition(db, workspace, item.id), item)
    stats = profile(db, workspace, item, schema)
    header = dict(import_id=str(item.id), config_digest=item.config_digest,
                  business_key=schema.business_key, columns=item.columns, summary=stats)
    buf = BytesIO()
    buf.write(json.dumps(header, ensure_ascii=False).encode()[:-1] + b',"records":[')
    original = versions.alias("original")
    query = query.outerjoin(original, sa.and_(
        original.c.workspace_id == workspace, original.c.import_id == versions.c.import_id,
        original.c.ordinal == versions.c.related_ordinal,
        original.c.valid_from == versions.c.related_valid_from)).add_columns(
            original.c.fields.label("original"))
    seen = dict.fromkeys(item.counts(), 0)
    with db.execute(query.execution_options(yield_per=100)) as rows:
        for i, row in enumerate(rows, 1):
            if row.ordinal != i or row.outcome not in seen:
                raise HTTPException(409)
            seen[row.outcome] += 1
            if i > 1:
                buf.write(b",")
            entry = dict(ordinal=i, valid_from=row.valid_from, outcome=row.outcome, fields=row.fields)
            if row.value_types:
                entry["value_types"] = row.value_types
            if row.related_ordinal:
                entry.update(relationship(schema, row, row.original))
            buf.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode())
    if seen != item.counts():
        raise HTTPException(409)
    buf.write(b"]}")
    return Response(buf.getvalue(), media_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="reconciliation-{item.id}.json"',
        "X-Content-Type-Options": "nosniff"})


@router.get("/{import_id}/export", response_class=Response)
def export(request: Request, import_id: UUID, revision: Revision = None,
           kind: Literal["valid", "invalid", "findings", "accepted", "duplicate", "conflict", "reconciliation"] | None = None):
    """Export original values by outcome or a structured JSON report."""
    with request.app.state.session() as db:
        workspace, item, query = completed(request, db, import_id, revision)
        if kind and not item.config_digest:
            raise HTTPException(409)
        if kind == "findings":
            output = report(db, workspace, item, query)
            output.headers["X-Import-Revision"] = str(item.revision)
            return output
        if kind == "reconciliation" and item.reconciled:
            output = reconciliation_report(db, workspace, item, query)
            output.headers["X-Import-Revision"] = str(item.revision)
            return output
        counts = item.counts()
        category = kind or ("accepted" if item.reconciled else "valid" if item.config_digest else "processed")
        if category not in counts:
            raise HTTPException(422)
        # Encode incrementally rather than materializing another full Unicode copy.
        encoded = BytesIO()
        output = TextIOWrapper(encoded, encoding="utf-8", newline="")
        writer = csv.writer(output, quoting=csv.QUOTE_ALL)
        writer.writerow(map(spreadsheet_cell, item.columns))
        count = 0
        with db.execute(query.where(versions.c.outcome == category)
                        .execution_options(yield_per=250)) as rows:
            for row in rows:
                writer.writerow(map(spreadsheet_cell, row.fields))
                count += 1
        if count != counts[category]:
            raise HTTPException(409)
        output.flush()
        return Response(encoded.getvalue(), media_type="text/csv", headers={
            "X-Import-Revision": str(item.revision),
            "Content-Disposition": f'attachment; filename="{category}-{import_id}.csv"',
            "X-Content-Type-Options": "nosniff"})
