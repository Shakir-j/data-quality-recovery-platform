import asyncio
from contextlib import asynccontextmanager
import json
import logging
import os
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError, ProgrammingError, TimeoutError
from sqlalchemy.orm import sessionmaker
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from . import analysis, corrections, imports, monitoring, repairs, sessions
from .csv_input import InvalidCSV
from .json_input import InvalidJSON
from .config import Settings
from .database import make_engine, ready

log = logging.getLogger("uvicorn.error")
PREFIX = "/api/v1"
PREVIEW_ORIGIN = "https://shakir-j.github.io"
LIVE = PREFIX + "/health/live"
READY = PREFIX + "/health/ready"
ERRORS = {
    401: ("SESSION_EXPIRED", "Session expired or invalid. Open a new workspace."),
    403: ("FORBIDDEN", "This request is not allowed."),
    404: ("NOT_FOUND", "Resource not found."),
    405: ("METHOD_NOT_ALLOWED", "Unsupported method."),
    408: ("UPLOAD_TIMEOUT", "Upload timed out. Retry with the same file."),
    409: ("CONFLICT", "Request conflicts with the saved import. Reload and check the schema or processing status."),
    412: ("WORKSPACE_CHANGED", "Workspace changed in another tab. Reload before continuing."),
    413: ("TOO_LARGE", "Choose a CSV or JSON file up to 4 MiB."),
    415: ("CSV_REQUIRED", "Upload an uncompressed text/csv file."),
    429: ("QUOTA", "Workspace limit reached (20 imports or 16 MiB)."),
    422: ("INVALID_REQUEST", "Check the request format."),
    500: ("INTERNAL_ERROR", "Could not complete the request."),
    503: ("UNAVAILABLE", "Workspace storage is temporarily unavailable."),
}


class Health(BaseModel):
    status: Literal["live", "ready"]


class ExportLimit:
    """Hold a slot until the buffered response has actually been sent."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].endswith("/export"):
            return await self.app(scope, receive, send)
        slots = scope["app"].state.exports
        if slots.locked():
            response = JSONResponse({"error": {
                "code": "EXPORT_BUSY", "message": "Downloads are busy. Try again.",
                "request_id": uuid4().hex, "retryable": True,
            }}, status_code=503, headers={"Cache-Control": "no-store", "Retry-After": "2"})
            return await response(scope, receive, send)
        async with slots:
            return await self.app(scope, receive, send)


def create_app(settings: Settings, *, test_connection=None):
    hosted = settings.production and test_connection is None
    @asynccontextmanager
    async def lifespan(app):
        engine = None if test_connection is not None else make_engine(settings)
        app.state.uploads = asyncio.Semaphore(1 if hosted else 2)
        app.state.exports = asyncio.Semaphore(1 if hosted else 2)
        app.state.bean_demo = None
        if engine is not None and not settings.production and os.getenv("DQP_BEAN_ARCHIVE"):
            from .bean_demo import initialize
            app.state.bean_demo = initialize(os.environ["DQP_BEAN_ARCHIVE"])
        app.state.session = sessionmaker(
            bind=engine if engine is not None else test_connection,
            join_transaction_mode="create_savepoint",
        )
        if hosted:
            from .hosted import Runner
            app.state.runner = Runner(app.state.session)
            app.state.runner.thread.start()
        try:
            yield
        finally:
            if hosted:
                await asyncio.to_thread(app.state.runner.close)
            if engine is not None:
                engine.dispose()

    api = FastAPI(title="Data Quality and Recovery Platform", lifespan=lifespan,
                  docs_url=None if hosted else "/docs", redoc_url=None if hosted else "/redoc",
                  redirect_slashes=not hosted)
    api.state.settings = settings
    hosts = [urlsplit(settings.origin).hostname]
    if not settings.production:
        hosts.extend(["localhost", "127.0.0.1"])
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    def failure(request, status, problem=None):
        code, message = problem or ERRORS.get(status, ERRORS[500])
        response = JSONResponse({"error": {
            "code": code, "message": message, "request_id": request.state.request_id,
            "retryable": status in (408, 503),
        }}, status_code=status)
        if status == 401 and settings.cookie in request.cookies:
            response.delete_cookie(settings.cookie, path="/", secure=settings.production,
                                   httponly=True, samesite="strict")
        return response

    @api.middleware("http")
    async def protect(request: Request, call_next):
        request.state.request_id = uuid4().hex
        if request.method not in ("GET", "HEAD", "OPTIONS") and (
            request.headers.getlist("origin") != [settings.origin]
            or request.headers.getlist("x-dqp-request") != ["1"]
        ):
            response = failure(request, 403)
        else:
            try:
                response = await call_next(request)
            except Exception as exc:
                log.error(json.dumps({"request": request.state.request_id, "error": type(exc).__name__}))
                response = failure(request, 500)
        if hosted:
            if (request.method == "POST" and request.url.path.endswith(("/start", "/analysis"))
                    and response.status_code in (500, 503)):
                request.app.state.runner.wake.set()
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = ("frame-ancestors 'none'; default-src 'self'; "
            "style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'" if hosted
            else "frame-ancestors 'none'")
        response.headers["X-Request-ID"] = request.state.request_id
        route = request.scope.get("route")
        # Only the two public GETs can be read from Pages. No credentials or preflight grants.
        if settings.production and request.method == "GET" and getattr(route, "path", None) in (LIVE, READY):
            response.headers.add_vary_header("Origin")
            if request.headers.getlist("origin") == [PREVIEW_ORIGIN]:
                response.headers["Access-Control-Allow-Origin"] = PREVIEW_ORIGIN
        log.info(json.dumps({"request": request.state.request_id, "method": request.method,
                             "route": getattr(route, "path", "unmatched"), "status": response.status_code}))
        return response

    @api.exception_handler(HTTPException)
    async def http_error(request, exc):
        if exc.status_code == 429 and exc.detail == "DEMO_BUSY":
            return failure(request, 429, ("DEMO_BUSY", "Demo capacity reached. Try again later."))
        if exc.status_code == 415 and exc.detail == "JSON_REQUIRED":
            return failure(request, 415, ("JSON_REQUIRED", "Send uncompressed application/json."))
        if exc.status_code == 413 and exc.detail == "EDIT_TOO_LARGE":
            return failure(request, 413, (exc.detail, "Reduce correction data to 128 KiB or less."))
        if exc.status_code == 415 and request.url.path.endswith("/json"):
            return failure(request, 415, ("JSON_REQUIRED", "Send uncompressed application/json."))
        if exc.status_code in (409, 422) and isinstance(exc.detail, dict) and "correction" in exc.detail:
            return failure(request, exc.status_code, ("CORRECTION", exc.detail["correction"]))
        if exc.status_code == 413 and exc.detail == "SCHEMA_TOO_LARGE":
            return failure(request, 413, (exc.detail, "Reduce schema settings to 128 KiB or less."))
        if exc.status_code == 422 and isinstance(exc.detail, dict) and "schema" in exc.detail:
            return failure(request, 422, ("INVALID_SCHEMA", exc.detail["schema"]))
        if exc.status_code == 503 and exc.detail == "UPLOAD_BUSY":
            return failure(request, 503, ("UPLOAD_BUSY", "Uploads are busy. Retry with the same file."))
        return failure(request, exc.status_code)

    @api.exception_handler(InvalidCSV)
    async def csv_error(request, exc):
        if isinstance(exc, InvalidJSON):
            return failure(request, 422, ("INVALID_JSON", str(exc)))
        return failure(request, 422, ("INVALID_CSV", str(exc)))

    @api.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return failure(request, 422)

    @api.exception_handler(OperationalError)
    @api.exception_handler(TimeoutError)
    @api.exception_handler(ProgrammingError)
    async def unavailable(request, exc):
        log.warning(json.dumps({"request": request.state.request_id, "error": type(exc).__name__}))
        return failure(request, 503)

    @api.get(LIVE, tags=["health"])
    def live() -> Health:
        if hosted and not api.state.runner.healthy():
            raise HTTPException(503)
        return Health(status="live")

    @api.get(READY, tags=["health"])
    def readiness(request: Request) -> Health:
        with request.app.state.session() as session:
            if not ready(session):
                raise HTTPException(503)
        return Health(status="ready")

    api.add_middleware(ExportLimit)
    api.include_router(sessions.router, prefix=PREFIX)
    api.include_router(imports.router, prefix=PREFIX)
    api.include_router(corrections.router, prefix=PREFIX)
    api.include_router(repairs.router, prefix=PREFIX)
    api.include_router(analysis.router, prefix=PREFIX)
    api.include_router(monitoring.router, prefix=PREFIX)
    if hosted:
        api.mount("/", StaticFiles(directory="static", html=True), name="web")
    return api


app = create_app(Settings.load())
