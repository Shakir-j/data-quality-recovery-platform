"""Create temporary browser workspaces. No raw session credentials."""
from alembic import op
import sqlalchemy as sa

revision = "0001_workspace"
down_revision = None


def upgrade():
    op.create_table(
        "workspaces",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("session_digest", sa.LargeBinary, nullable=False, unique=True),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("expires_at > created_at", name="valid_lifetime"),
        sa.CheckConstraint("status IN ('active', 'revoked')", name="valid_status"),
        sa.CheckConstraint("octet_length(session_digest) = 32", name="digest_length"),
    )
    op.create_index("ix_workspaces_expires_at", "workspaces", ["expires_at"])


def downgrade():
    op.drop_table("workspaces")
