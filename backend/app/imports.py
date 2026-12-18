"""Workspace-scoped CSV drafts, processing and completed results."""
import asyncio
import csv
from datetime import datetime
from io import StringIO
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import BaseModel
import sqlalchemy as sa
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from .csv_input import (CHUNK, MAX_BYTES, SETTINGS, InvalidCSV, check_name, digest,
                        inspect_csv, settings_digest, spreadsheet_cell)
from .database import chunks, imports, jobs, receipts, versions, workspaces
from .sessions import identity
from .job_state import stale

router = APIRouter(prefix="/imports", tags=["CSV imports"])
MAX_IMPORTS = 20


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
    columns: list[str]
    preview: list[list[str]]
    fingerprint: str


class History(BaseModel):
    items: list[Summary]
    total: int


class Record(BaseModel):
    ordinal: int
    fields: list[str]
    outcome: str
    empty_cells: int


class Results(BaseModel):
    items: list[Record]
    total: int


def owner(request, db, lock=False, expected=None):
    cookie = request.app.state.settings.cookie
    query = sa.select(workspaces.c.id).where(identity(request.cookies.get(cookie)))
    workspace = db.scalar(query.with_for_update() if lock else query)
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
        columns.extend([imports.c.columns, imports.c.preview, imports.c.fingerprint])
    return (sa.select(*columns).select_from(imports.outerjoin(jobs))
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


def store(request, data, filename, key, expected):
    fingerprint = digest(data)
    request_hash = digest((fingerprint + ":" + filename).encode())
    with request.app.state.session() as db:
        owner(request, db, expected=expected)
        if existing := replay(db, expected, key, request_hash):
            return existing, False

    # Parse outside the transaction. Another request may win while we parse.
    columns, preview, total = inspect_csv(data)
    with request.app.state.session.begin() as db:
        workspace = owner(request, db, lock=True, expected=expected)
        if existing := replay(db, workspace, key, request_hash):
            return existing, False
        count, size = db.execute(sa.select(sa.func.count(), sa.func.sum(imports.c.byte_count))
                                 .where(imports.c.workspace_id == workspace)).one()
        if count >= MAX_IMPORTS or (size or 0) + len(data) > 16 * 1024 * 1024:
            raise HTTPException(429)
        import_id = uuid4()
        db.execute(imports.insert().values(
            id=import_id, workspace_id=workspace, filename=filename, byte_count=len(data),
            fingerprint=fingerprint, total=total, columns=columns, preview=preview,
            settings=SETTINGS, settings_digest=settings_digest(SETTINGS)))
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
                 idempotency_key: Annotated[UUID, Header()], workspace_id: UUID | None = None) -> Detail:
    """Send raw UTF-8 bytes. Retry with the same UUID and filename. A new UUID creates a new draft."""
    workspace = await run_in_threadpool(authorize, request, workspace_id)
    check_name(filename)
    if (request.headers.get("content-type", "").split(";")[0].lower() != "text/csv"
            or request.headers.get("content-encoding", "identity") != "identity"):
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
                                                   idempotency_key, workspace)
    response.status_code = 201 if created else 200
    return detail


Offset = Annotated[int, Query(ge=0, le=10000)]
Limit = Annotated[int, Query(ge=1, le=50)]


@router.get("")
def history(request: Request, offset: Offset = 0, limit: Limit = 10,
            workspace_id: UUID | None = None) -> History:
    with request.app.state.session() as db:
        workspace = owner(request, db, expected=workspace_id)
        query = select_imports(workspace).order_by(imports.c.created_at.desc(), imports.c.id.desc())
        total = db.scalar(sa.select(sa.func.count()).where(imports.c.workspace_id == workspace))
        return History(items=list(db.execute(query.limit(limit).offset(offset)).mappings()), total=total)


@router.get("/{import_id}")
def details(request: Request, import_id: UUID) -> Detail:
    """Preview, metadata, current state and durable processing counts."""
    with request.app.state.session() as db:
        return lookup(db, owner(request, db), import_id)


@router.post("/{import_id}/start", status_code=202)
def start(request: Request, import_id: UUID) -> Detail:
    """The import ID identifies the single allowed processing job. Replays return its current state."""
    with request.app.state.session.begin() as db:
        workspace = owner(request, db, lock=True)
        item = lookup(db, workspace, import_id)
        if item.status == "preview":
            db.execute(jobs.insert().values(workspace_id=workspace, import_id=import_id, status="queued"))
        return lookup(db, workspace, import_id)


def completed(request, db, import_id):
    workspace = owner(request, db)
    item = lookup(db, workspace, import_id)
    if item.status != "completed" or item.checkpoint != item.total:
        raise HTTPException(409)
    query = (sa.select(versions).where(versions.c.workspace_id == workspace,
                                        versions.c.import_id == import_id, versions.c.valid_from == 1)
             .order_by(versions.c.ordinal))
    return item, query


@router.get("/{import_id}/results")
def results(request: Request, import_id: UUID, offset: Offset = 0, limit: Limit = 25,
            rejected_only: bool = False) -> Results:
    """Return original fields and structural outcomes, including records with the wrong width."""
    with request.app.state.session() as db:
        item, query = completed(request, db, import_id)
        if rejected_only:
            query = query.where(versions.c.outcome == "wrong_width")
        rows = db.execute(query.limit(limit).offset(offset)).mappings()
        return Results(items=list(rows), total=item.rejected if rejected_only else item.total)


@router.get("/{import_id}/export", response_class=Response,
            responses={200: {"content": {"text/csv": {}}}})
def export(request: Request, import_id: UUID):
    """Export structurally processed records in original order with spreadsheet formula guards."""
    with request.app.state.session() as db:
        item, query = completed(request, db, import_id)
        output = StringIO(newline="")
        writer = csv.writer(output, quoting=csv.QUOTE_ALL)
        writer.writerow(map(spreadsheet_cell, item.columns))
        count = 0
        with db.execute(query.where(versions.c.outcome == "processed")
                        .execution_options(yield_per=250)) as rows:
            for row in rows:
                writer.writerow(map(spreadsheet_cell, row.fields))
                count += 1
        if count != item.processed:
            raise HTTPException(409)
        return Response(output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="processed-{import_id}.csv"',
                                 "X-Content-Type-Options": "nosniff"})
