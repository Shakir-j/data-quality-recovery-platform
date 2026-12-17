import sqlalchemy as sa

from .config import Settings

HEAD = "0001_workspace"
metadata = sa.MetaData()
workspaces = sa.Table(
    "workspaces", metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("session_digest", sa.LargeBinary, nullable=False, unique=True),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("expires_at > created_at", name="valid_lifetime"),
    sa.CheckConstraint("status IN ('active', 'revoked')", name="valid_status"),
    sa.CheckConstraint("octet_length(session_digest) = 32", name="digest_length"),
    sa.Index("ix_workspaces_expires_at", "expires_at"),
)


def make_engine(settings: Settings):
    return sa.create_engine(
        settings.database, pool_pre_ping=True, pool_size=3, max_overflow=0,
        pool_timeout=3, hide_parameters=True,
        connect_args={"connect_timeout": 3, "options": "-c statement_timeout=5000"},
    )


def ready(conn):
    if conn.scalar(sa.text("SELECT to_regclass('alembic_version')")) is None:
        return False
    if conn.scalars(sa.text("SELECT version_num FROM alembic_version")).all() != [HEAD]:
        return False
    conn.execute(sa.select(workspaces).limit(0))
    return True
