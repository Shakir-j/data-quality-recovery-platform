"""Revision-scoped advisory analysis. No rewrite of existing data."""
from alembic import op
import sqlalchemy as sa

revision = "0006_analysis"
down_revision = "0005_revisions"


def upgrade():
    op.create_table(
        "analysis",
        sa.Column("workspace_id", sa.Uuid, nullable=False),
        sa.Column("import_id", sa.Uuid, sa.ForeignKey("jobs.import_id"), primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="0"),
        sa.Column("generation", sa.Integer, nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("report", sa.JSON(none_as_null=True)),
        sa.Column("flagged", sa.Integer),
        sa.CheckConstraint("revision BETWEEN 1 AND 101 AND attempt BETWEEN 0 AND 3 AND generation BETWEEN 1 AND 3",
                           name="analysis_bounds"),
        sa.CheckConstraint("status IN ('queued','running','retry','completed','failed','cancelled')",
                           name="analysis_status"),
        sa.CheckConstraint("(status='completed') = (report IS NOT NULL) AND "
                           "(status='completed') = (flagged IS NOT NULL) AND flagged BETWEEN 0 AND 10000",
                           name="analysis_publication"),
        sa.ForeignKeyConstraint(["workspace_id", "import_id"], ["imports.workspace_id", "imports.id"]),
    )
    op.create_index("ix_active_analysis", "analysis", ["import_id"], unique=True,
                    postgresql_where=sa.text("status IN ('queued','running','retry')"))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM analysis)")):
        raise RuntimeError("Cannot discard analysis history.")
    op.drop_table("analysis")
