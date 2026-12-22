"""Workspace-scoped contracts and read-only, revision-consistent monitoring."""
import json
from datetime import datetime
from itertools import islice
from typing import Annotated, Literal
from uuid import UUID, uuid4

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field, model_validator
from starlette.concurrency import run_in_threadpool

from . import drift, json_input
from .csv_input import digest, records, settings_digest
from .database import analysis, chunks, configs, corrections, datasets, imports, jobs, links, templates, versions
from .imports import definition, lookup, owner, read_config, unique_keys
from .job_state import stale
from .validation import Schema, Strict

router = APIRouter(tags=["Monitoring"])
Count = Annotated[int, Field(ge=0, le=10000)]
NAME_PATTERN = r"^[^\x00-\x1f\x7f]+$"


class Named(Strict):
    name: str = Field(min_length=1, max_length=80, pattern=NAME_PATTERN)

    @model_validator(mode="after")
    def clean(self):
        if not self.name.strip() or self.name != self.name.strip():
            raise ValueError("Use a nonblank name without outer spaces.")
        return self


class Contract(Named):
    format: Literal["rules-v1"]
    version: int = Field(ge=1, le=40)
    config: Schema

    @model_validator(mode="after")
    def valid(self):
        names = [c.name.strip().casefold() for c in self.config.columns]
        if "" in names or len(set(names)) != len(names) or self.config.business_key is None:
            raise ValueError("Check column names and identity settings.")
        self.config.check_draft()
        if len(self.model_dump_json().encode()) > 130000:
            raise ValueError("Template too large.")
        return self


class Counts(Strict):
    total: int = Field(ge=1, le=10000)
    accepted: Count
    invalid: Count
    duplicates: Count
    conflicts: Count
    missing: int = Field(ge=0, le=640000)
    cells: int = Field(ge=0, le=640000)

    def consistent(self, schema):
        width = len(schema.columns)
        keys = schema.business_key or []
        mandatory = sum(col.required or i in keys for i, col in enumerate(schema.columns))
        passed = self.total - self.invalid
        # Every passing row has all mandatory cells. Wrong-width rows contribute no cells.
        return (passed == self.accepted+self.conflicts+self.duplicates
                and (not passed or self.accepted > 0)
                and (not self.conflicts or 0 < len(keys) < width)
                and self.cells % width == 0 and passed <= self.cells//width <= self.total
                and self.missing <= self.cells - passed*mandatory)


class Baseline(Named):
    format: Literal["source-v1"]
    contract: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: str = Field(max_length=40)
    source: Counts


def invalid(message):
    raise HTTPException(422, detail={"schema": message})


def decode(raw, model):
    try:
        obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
        # Reject NUL and lone surrogates before binding text or nested JSON to PostgreSQL.
        def check(x):
            if isinstance(x, str):
                if "\0" in x:
                    raise ValueError
                x.encode()
            elif isinstance(x, (dict, list)):
                for v in x.values() if isinstance(x, dict) else x:
                    check(v)
        check(obj)
        return model.model_validate(obj)
    except (ValueError, RecursionError, OverflowError):
        invalid("Invalid monitoring file or settings. Check the format, unique names, identity and validation rules.")


@router.get("/datasets")
def catalog(request: Request, workspace_id: UUID | None = None):
    with request.app.state.session() as db:
        workspace = owner(request, db, expected=workspace_id)
        return db.execute(sa.select(datasets.c.id, datasets.c.name, sa.func.count(links.c.import_id).label("count"))
                          .outerjoin(links).where(datasets.c.workspace_id == workspace)
                          .group_by(datasets.c.id).order_by(datasets.c.name)).mappings().all()


def register(request, raw, template, expected, importing=False):
    obj = decode(raw, Contract if template else Named)
    if importing and obj.version != 1:
        invalid("Use an exported v1 copy to create a new template.")
    table = templates if template else datasets
    with request.app.state.session.begin() as db:
        workspace = owner(request, db, lock=True, expected=expected)
        scope = table.c.workspace_id == workspace
        named = sa.and_(scope, table.c.name == obj.name)
        if template:
            last = db.execute(sa.select(table).where(named).order_by(table.c.version.desc()).limit(1)).first()
            if last and last.version == obj.version and last.definition == obj.config.stored():
                return {"version": last.version}
            if obj.version != (last.version if last else 0)+1:
                invalid("Version already exists or is out of sequence. Reload templates or use another name.")
        elif existing := db.scalar(sa.select(table.c.id).where(named)):
            return {"id": existing}
        if db.scalar(sa.select(sa.func.count()).select_from(table).where(scope)) >= (40 if template else 20):
            invalid("Workspace full. Limit of 20 datasets and 40 saved rule versions.")
        values = dict(workspace_id=workspace, name=obj.name)
        if template:
            db.execute(table.insert().values(**values, version=obj.version, definition=obj.config.stored()))
            return {"version": obj.version}
        ident = uuid4()
        db.execute(table.insert().values(**values, id=ident))
        return {"id": ident}


@router.post("/datasets")
async def add_dataset(request: Request, workspace_id: UUID | None = None):
    return await run_in_threadpool(register, request, await read_config(request), False, workspace_id)


@router.post("/templates")
async def add_template(request: Request, workspace_id: UUID | None = None):
    return await run_in_threadpool(register, request, await read_config(request), True, workspace_id)


@router.post("/templates/import")
async def import_template(request: Request, workspace_id: UUID | None = None):
    return await run_in_threadpool(register, request, await read_config(request), True, workspace_id, True)


@router.get("/templates")
def library(request: Request, workspace_id: UUID | None = None):
    with request.app.state.session() as db:
        workspace = owner(request, db, expected=workspace_id)
        return [dict(format="rules-v1", name=r.name, version=r.version, config=r.definition)
                for r in db.execute(sa.select(templates).where(templates.c.workspace_id == workspace)
                                    .order_by(templates.c.name, templates.c.version.desc()))]


def history(db, workspace, dataset, include_missing=False):
    # One statement captures both the latest revision and its original receipt, even during approvals.
    link = links.join(imports).outerjoin(jobs, jobs.c.import_id == imports.c.id)
    link = link.outerjoin(configs, configs.c.import_id == imports.c.id).outerjoin(corrections, sa.and_(
        corrections.c.import_id == imports.c.id, corrections.c.revision == 2)).outerjoin(analysis, sa.and_(
            analysis.c.import_id == jobs.c.import_id, analysis.c.revision == jobs.c.revision))
    query = sa.select(imports.c.id, imports.c.filename, imports.c.total, imports.c.created_at,
                      sa.case((stale(), "interrupted"), else_=jobs.c.status).label("status"),
                      jobs.c.revision, jobs.c.processed, jobs.c.rejected, jobs.c.duplicates, jobs.c.conflicts,
                      jobs.c.profile.label("saved_profile"), configs.c.definition, corrections.c.previous_stats,
                      analysis.c.status.label("analysis"), analysis.c.flagged,
                      analysis.c.report["reason"].as_string().label("reason")).select_from(link).where(
        links.c.workspace_id == workspace, links.c.dataset_id == dataset).order_by(imports.c.created_at, imports.c.id)
    items = []
    for r in db.execute(query):
        item = dict(id=r.id, filename=r.filename, created_at=r.created_at, status=r.status or "preview",
                    revision=r.revision or 1, total=r.total)
        if r.status == "completed":
            schema = Schema.model_validate(r.definition)
            width = len(schema.columns)
            source = r.previous_stats if r.revision > 1 else r._mapping
            if include_missing:
                item["missing"] = source["saved_profile"]["missing"]
            item.update(contract=settings_digest(drift.canonical(schema)),
                        source=drift.metrics(r.total, width, source),
                        current=drift.metrics(r.total, width, r._mapping),
                        analysis="insufficient" if r.reason else r.analysis,
                        flagged=None if r.reason else r.flagged)
        items.append(item)
    return items


def dataset_name(db, workspace, dataset):
    name = db.scalar(sa.select(datasets.c.name).where(datasets.c.workspace_id == workspace, datasets.c.id == dataset))
    if not name:
        raise HTTPException(404)
    return name


@router.get("/datasets/{dataset}")
def timeline(request: Request, dataset: UUID):
    with request.app.state.session() as db:
        workspace = owner(request, db)
        return dict(name=dataset_name(db, workspace, dataset), items=history(db, workspace, dataset))


@router.get("/imports/{ident}/drift")
def preview(request: Request, ident: UUID,
            name: Annotated[str | None, Query(max_length=80, pattern=NAME_PATTERN)] = None,
            version: Annotated[int | None, Query(ge=1, le=40)] = None):
    with request.app.state.session() as db:
        workspace = owner(request, db)
        item = lookup(db, workspace, ident)
        if item.status != "preview" or not item.reconciled:
            raise HTTPException(409)
        missing = None
        if (name is None) != (version is None):
            invalid("Select both a template name and a version.")
        if name is not None:
            data = db.scalar(sa.select(templates.c.definition).where(
                templates.c.workspace_id == workspace, templates.c.name == name, templates.c.version == version))
            if not data:
                raise HTTPException(404)
            label = f"{name} · v{version}"
        else:
            dataset = db.scalar(sa.select(links.c.dataset_id).where(links.c.workspace_id == workspace,
                                                                    links.c.import_id == ident))
            if dataset is None:
                return {}
            rows = history(db, workspace, dataset, include_missing=True)
            pos = next(i for i, r in enumerate(rows) if r["id"] == ident)
            old = next((r for r in reversed(rows[:pos]) if "contract" in r), None)
            if old is None:
                return {}
            data = definition(db, workspace, old["id"]).definition
            if old["source"]["cells"] >= len(data["columns"])*drift.MIN_ROWS:
                missing = old["missing"]
            label = f"{old['filename']} · source R1 · {old['created_at'].isoformat()}"
        before = Schema.model_validate(data)
        saved = definition(db, workspace, ident)
        raw = b"".join(db.scalars(sa.select(chunks.c.payload).where(
            chunks.c.workspace_id == workspace, chunks.c.import_id == ident).order_by(chunks.c.sequence)))
    if digest(raw) != item.fingerprint:
        raise HTTPException(409)
    adapter = json_input.records if item.parser == json_input.SETTINGS["parser"] else records
    sample = list(islice(adapter(raw), 1, 201))
    mapped = drift.remap(before, item.columns)
    findings = drift.structural(before, item.columns, Schema.model_validate(saved.definition) if saved else None)
    findings.extend(drift.observed(before, item.columns, sample, missing))
    return dict(label=label, sample=len(sample), findings=findings, config=mapped.stored() if mapped else None)


def compare(request, dataset, target, baseline=None, raw=None):
    with request.app.state.session() as db:
        workspace = owner(request, db)
        name = dataset_name(db, workspace, dataset)
        rows = history(db, workspace, dataset)
        index = next((i for i, r in enumerate(rows) if r["id"] == target and "contract" in r), None)
        if index is None:
            raise HTTPException(404)
        now = rows[index]
        fields, changes, findings = [], [], []
        if raw is not None:
            previous = decode(raw, Baseline)
            m = previous.source
            schema = Schema.model_validate(definition(db, workspace, target).definition)
            try:
                earlier = datetime.fromisoformat(previous.created_at) < now["created_at"]
            except (ValueError, TypeError):
                earlier = False
            if (not earlier or previous.name != name or previous.contract != now["contract"]
                    or not m.consistent(schema)):
                invalid("Choose an earlier source summary with the same dataset name, rules and consistent counts.")
            changes, findings = drift.changes(m.model_dump(), now["source"], len(schema.columns))
            minimum = min(m.total, now["total"])
            note = "User-supplied totals only. File authenticity cannot be verified."
            prior = previous.created_at
        else:
            old = next((r for r in reversed(rows[:index]) if "contract" in r and (
                r["id"] == baseline if baseline else r["contract"] == now["contract"])), None)
            if old is None:
                if baseline:
                    raise HTTPException(404)
                return dict(note="No earlier compatible completed import.", findings=[], fields=[], changes=[])
            prior = old["id"]
            ids = (prior, target)
            schemas = {r.import_id: Schema.model_validate(r.definition) for r in db.execute(
                sa.select(configs).where(configs.c.workspace_id == workspace, configs.c.import_id.in_(ids)))}
            if old["contract"] != now["contract"]:
                findings = drift.structural(schemas[prior], [c.name for c in schemas[target].columns], schemas[target])
                return dict(prior=prior, note="Different contracts. Schema only.", findings=findings, fields=[], changes=[])
            changes, findings = drift.changes(old["source"], now["source"], len(schemas[target].columns))
            profiles = {k: {c.name: drift.Profile(c) for c in v.columns} for k, v in schemas.items()}
            query = sa.select(versions.c.import_id, versions.c.fields).where(
                versions.c.workspace_id == workspace, versions.c.import_id.in_(ids), versions.c.valid_from == 1)
            for ident, values in db.execute(query.execution_options(yield_per=250)):
                group = profiles[ident]
                if len(values) == len(group):
                    for profile, value in zip(group.values(), values):
                        profile.add(value)
            fields, alerts = drift.compare_fields(profiles[prior], profiles[target], drift.key_names(schemas[target]))
            findings.extend(alerts)
            minimum = min(old["total"], now["total"])
            note = "Matched rules. Observations are advisory."
        if minimum < drift.MIN_ROWS:
            note += f" Statistical warnings need at least {drift.MIN_ROWS} rows in each import."
        return dict(prior=prior, note=note, findings=findings, fields=fields, changes=changes)


@router.get("/datasets/{dataset}/compare/{target}")
def comparison(request: Request, dataset: UUID, target: UUID, baseline: UUID | None = None):
    return compare(request, dataset, target, baseline)


@router.post("/datasets/{dataset}/compare/{target}")
async def portable(request: Request, dataset: UUID, target: UUID):
    return await run_in_threadpool(compare, request, dataset, target, raw=await read_config(request))
