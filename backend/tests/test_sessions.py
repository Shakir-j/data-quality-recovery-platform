"""Real PostgreSQL tests. Each test runs inside its own rolled-back schema."""
from contextlib import contextmanager
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from alembic import command
from alembic.config import Config
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import HEAD, make_engine, workspaces
from app.main import create_app

SESSION = "/api/v1/session"
READY = "/api/v1/health/ready"
LIVE = "/api/v1/health/live"


@pytest.fixture
def settings():
    config = Settings.load()
    assert not config.production and config.database.host == "127.0.0.1"
    assert config.database.port == 45432 and config.database.database == "dataquality"
    return config


@pytest.fixture
def isolated(settings):
    engine = make_engine(settings)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            try:
                name = "test_" + uuid4().hex
                conn.execute(sa.schema.CreateSchema(name))
                conn.exec_driver_sql(f"SET LOCAL search_path TO {name}")
                assert conn.scalar(sa.text("select current_schema()")) == name
                yield conn
            finally:
                outer.rollback()
    finally:
        engine.dispose()


def upgrade(conn):
    config = Config("alembic.ini")
    config.attributes["connection"] = conn
    command.upgrade(config, "head")


@pytest.fixture
def db(isolated):
    upgrade(isolated)
    return isolated


@contextmanager
def browser(settings, conn):
    with TestClient(create_app(settings, test_connection=conn), base_url=settings.origin,
                    headers={"Origin": settings.origin, "X-DQP-Request": "1"}) as client:
        yield client


def test_migration_readiness_and_repeated_upgrade(settings, isolated):
    assert isolated.dialect.server_version_info[0] == 18
    with browser(settings, isolated) as client:
        assert client.get(LIVE).json() == {"status": "live"}
        assert client.get(READY).status_code == 503
        upgrade(isolated)
        upgrade(isolated)
        assert isolated.scalar(sa.text("select version_num from alembic_version")) == HEAD
        assert set(sa.inspect(isolated).get_table_names()) == {
            "alembic_version", "workspaces", "imports", "input_chunks", "idempotency_keys",
            "jobs", "record_versions", "import_configs", "findings", "corrections", "analysis",
            "datasets", "dataset_imports", "template_versions",
        }
        assert client.get(READY).json() == {"status": "ready"}


def test_session_lifecycle_and_revocation(settings, db):
    with browser(settings, db) as client:
        anonymous = client.get(SESSION)
        assert anonymous.status_code == 401 and "set-cookie" not in anonymous.headers
        first = client.post(SESSION)
        assert first.status_code == 201
        cookie = first.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie
        token = client.cookies[settings.cookie]
        assert token not in first.text
        assert db.scalar(sa.select(workspaces.c.session_digest)) == sha256(token.encode()).digest()
        assert client.get(SESSION).json() == first.json()
        resumed = client.post(SESSION)
        assert resumed.status_code == 200 and resumed.json() == first.json()
        assert client.delete(SESSION).status_code == 204
        client.cookies.set(settings.cookie, token)
        assert client.get(SESSION).status_code == 401


def test_expired_and_invalid_sessions(settings, db):
    with browser(settings, db) as client:
        client.cookies.set(settings.cookie, "invalid")
        invalid = client.get(SESSION)
        assert invalid.status_code == 401 and "Max-Age=0" in invalid.headers["set-cookie"]
        client.cookies.clear()
        client.post(SESSION)
        now = sa.func.now()
        db.execute(workspaces.update().values(created_at=now - timedelta(days=2),
                                              expires_at=now - timedelta(days=1)))
        assert client.get(SESSION).status_code == 401


def test_workspace_boundary(settings, db):
    with browser(settings, db) as a, browser(settings, db) as b:
        first = a.post(SESSION).json()
        second = b.post(SESSION).json()
        assert first["id"] != second["id"]
        forbidden = b.get(SESSION, params={"workspace_id": first["id"]})
        assert forbidden.status_code == 404 and first["id"] not in forbidden.text
        assert b.get(SESSION, params={"workspace_id": second["id"]}).json() == second
        assert b.delete(SESSION).status_code == 204
        assert a.get(SESSION).json() == first


def test_origin_and_csrf_guard(settings, db):
    with browser(settings, db) as client:
        assert client.post(SESSION, headers={"Origin": "https://bad.invalid"}).status_code == 403
        assert client.post(SESSION, headers={"X-DQP-Request": ""}).status_code == 403
        first = client.post(SESSION).json()
        assert client.delete(SESSION, headers={"Origin": "null"}).status_code == 403
        assert client.get(SESSION).json() == first


def test_production_cookie(settings, db):
    https = Settings(settings.database, "https://example.test", True)
    with browser(https, db) as client:
        cookie = client.post(SESSION).headers["set-cookie"]
        assert cookie.startswith("__Host-dqp=") and "Secure" in cookie
        assert "Domain=" not in cookie and "Path=/" in cookie
        assert client.get(SESSION).status_code == 200
