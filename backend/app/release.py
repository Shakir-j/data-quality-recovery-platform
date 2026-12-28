"""Container entry point. DDL runs only in the explicit operator command."""
import os
import sys
import time

START = time.monotonic()

import sqlalchemy as sa
import uvicorn

from .config import Settings
from .database import make_engine, ready


def verify(engine, migrate=False):
    with engine.begin() as db:
        if db.dialect.server_version_info[0] != 18:
            raise RuntimeError("PostgreSQL 18 required")
        if migrate:
            from alembic import command
            from alembic.config import Config

            if not db.scalar(sa.text("SELECT pg_try_advisory_xact_lock(48219076)")):
                raise RuntimeError("Another migration is running")
            config = Config("alembic.ini")
            config.attributes["connection"] = db
            command.upgrade(config, "head")
            command.check(config)
        if not ready(db):
            raise RuntimeError("Schema is not current")


def main():
    try:
        settings = Settings.load()
        if not settings.production or sys.argv[1:] not in ([], ["migrate"]):
            raise ValueError("Expected production mode")
        port = int(os.getenv("PORT", "10000"))
        if not 1024 <= port <= 65535:
            raise ValueError("Invalid port")
        engine = make_engine(settings)
        checking = time.monotonic()
        try:
            verify(engine, migrate=len(sys.argv) == 2)
        finally:
            engine.dispose()
    except Exception as exc:
        raise SystemExit(f"Startup check failed ({type(exc).__name__}). Check mode, TLS, role and schema.") from None
    if len(sys.argv) == 1:
        print(f"Startup imports and config {checking - START:.2f}s, "
              f"database verification {time.monotonic() - checking:.2f}s. Starting Uvicorn.", flush=True)
        uvicorn.run("app.main:app", host="0.0.0.0", port=port, workers=1,
                    proxy_headers=False, access_log=False, limit_concurrency=24,
                    timeout_graceful_shutdown=10, timeout_keep_alive=5, ws="none")


if __name__ == "__main__":
    main()
