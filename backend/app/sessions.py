from datetime import datetime, timedelta
from hashlib import sha256
import re
import secrets
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
import sqlalchemy as sa
from starlette.exceptions import HTTPException

from .database import workspaces as ws

router = APIRouter(prefix="/session", tags=["session"])


class Workspace(BaseModel):
    id: UUID
    created_at: datetime
    expires_at: datetime


def identity(token: str | None):
    if not token or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise HTTPException(401)
    return sa.and_(
        ws.c.session_digest == sha256(token.encode("ascii")).digest(),
        ws.c.status == "active",
        ws.c.expires_at > sa.func.clock_timestamp(),
    )


@router.get("")
def current(request: Request, workspace_id: UUID | None = None) -> Workspace:
    """Only the cookie grants access. An optional id can narrow this to the expected workspace."""
    settings = request.app.state.settings
    check = identity(request.cookies.get(settings.cookie))
    with request.app.state.session() as session:
        row = session.execute(sa.select(ws).where(check)).mappings().one_or_none()
        if row is None:
            raise HTTPException(401)
        if workspace_id is not None and workspace_id != row.id:
            raise HTTPException(404)
        return Workspace.model_validate(row)


@router.post("", responses={201: {"model": Workspace}})
def open_workspace(request: Request, response: Response) -> Workspace:
    """Resume the supplied session or create a new one if there is no cookie."""
    settings = request.app.state.settings
    token = request.cookies.get(settings.cookie)
    with request.app.state.session.begin() as session:
        if token is not None:
            row = session.execute(
                ws.update().where(identity(token)).values(last_active_at=sa.func.now()).returning(ws)
            ).mappings().one_or_none()
            if row is None:
                raise HTTPException(401)
            return Workspace.model_validate(row)

        if settings.production:
            # Global admission bound also applies across overlapping deploys. No IP tracking.
            session.execute(sa.text("SELECT pg_advisory_xact_lock(48219077)"))
            recent = ws.c.created_at > sa.func.clock_timestamp() - timedelta(minutes=10)
            total, burst = session.execute(sa.select(sa.func.count(), sa.func.count().filter(recent))
                                           .select_from(ws)).one()
            if total >= 1000 or burst >= 20:
                raise HTTPException(429, "DEMO_BUSY")
        token = secrets.token_urlsafe(32)
        now = session.scalar(sa.select(sa.func.now()))
        workspace = Workspace(id=uuid4(), created_at=now,
                              expires_at=now + timedelta(seconds=settings.lifetime_seconds))
        session.execute(ws.insert().values(
            **workspace.model_dump(), last_active_at=now, status="active",
            session_digest=sha256(token.encode("ascii")).digest(),
        ))
    response.status_code = 201
    response.set_cookie(settings.cookie, token, max_age=settings.lifetime_seconds,
                        httponly=True, secure=settings.production, samesite="strict", path="/")
    return workspace


@router.delete("", status_code=204)
def revoke(request: Request, response: Response, workspace_id: UUID | None = None) -> None:
    settings = request.app.state.settings
    check = identity(request.cookies.get(settings.cookie))
    with request.app.state.session.begin() as session:
        target = check if workspace_id is None else sa.and_(check, ws.c.id == workspace_id)
        result = session.execute(ws.update().where(target).values(status="revoked"))
        if not result.rowcount:
            if workspace_id is not None and session.scalar(sa.select(ws.c.id).where(check)):
                raise HTTPException(412)
            raise HTTPException(401)
    response.delete_cookie(settings.cookie, path="/", secure=settings.production,
                           httponly=True, samesite="strict")
