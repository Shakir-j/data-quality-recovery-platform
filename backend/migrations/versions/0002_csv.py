"""Durable CSV drafts and one structural processing job per import."""
from alembic import op
import sqlalchemy as sa

revision = "0002_csv"
down_revision = "0001_workspace"


def import_ref():
    return sa.ForeignKeyConstraint(["workspace_id", "import_id"],
                                   ["imports.workspace_id", "imports.id"])


def upgrade():
    op.create_table(
        "imports",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("workspace_id", sa.Uuid, sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("filename", sa.String(128), nullable=False),
        sa.Column("byte_count", sa.Integer, nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("settings", sa.JSON, nullable=False),
        sa.Column("settings_digest", sa.String(64), nullable=False),
        sa.Column("columns", sa.JSON, nullable=False),
        sa.Column("preview", sa.JSON, nullable=False),
        sa.Column("total", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "id"),
        sa.CheckConstraint("total BETWEEN 1 AND 10000 AND byte_count BETWEEN 1 AND 4194304",
                           name="bounded_import"),
    )

    op.create_table(
        "input_chunks",
        sa.Column("workspace_id", sa.Uuid, nullable=False),
        sa.Column("import_id", sa.Uuid, primary_key=True),
        sa.Column("sequence", sa.Integer, primary_key=True),
        sa.Column("payload", sa.LargeBinary, nullable=False),
        sa.CheckConstraint("sequence BETWEEN 0 AND 15 AND octet_length(payload) BETWEEN 1 AND 262144",
                           name="bounded_chunk"),
        import_ref(),
    )

    op.create_table(
        "idempotency_keys",
        sa.Column("workspace_id", sa.Uuid, primary_key=True),
        sa.Column("operation", sa.String(24), primary_key=True),
        sa.Column("key", sa.Uuid, primary_key=True),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("import_id", sa.Uuid, nullable=False),
        import_ref(),
    )

    op.create_table(
        "jobs",
        sa.Column("workspace_id", sa.Uuid, nullable=False),
        sa.Column("import_id", sa.Uuid, primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("checkpoint", sa.Integer, nullable=False, server_default="0"),
        sa.Column("processed", sa.Integer, nullable=False, server_default="0"),
        sa.Column("rejected", sa.Integer, nullable=False, server_default="0"),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("error", sa.Text),
        sa.CheckConstraint("status IN ('queued','running','interrupted','completed','failed')",
                           name="job_state"),
        sa.CheckConstraint("checkpoint = processed + rejected AND processed >= 0 AND rejected >= 0",
                           name="reconciled_counts"),
        import_ref(),
    )

    op.create_table(
        "record_versions",
        sa.Column("workspace_id", sa.Uuid, nullable=False),
        sa.Column("import_id", sa.Uuid, primary_key=True),
        sa.Column("ordinal", sa.Integer, primary_key=True),
        sa.Column("valid_from", sa.Integer, primary_key=True),
        sa.Column("fields", sa.JSON, nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("empty_cells", sa.Integer, nullable=False),
        sa.CheckConstraint("ordinal > 0 AND valid_from = 1 AND empty_cells >= 0", name="initial_record"),
        sa.CheckConstraint("outcome IN ('processed','wrong_width')", name="structure_outcome"),
        import_ref(),
    )
    op.create_index("ix_import_history", "imports", ["workspace_id", "created_at", "id"])
    op.create_index("ix_job_selection", "jobs", ["status", "updated_at"])
    op.execute("""
        CREATE FUNCTION prevent_input_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Uploaded input is immutable';
        END;
        $$
    """)
    for table in ("input_chunks", "imports"):
        op.execute(f"""CREATE TRIGGER freeze_{table} BEFORE UPDATE OR DELETE ON {table}
                        FOR EACH ROW EXECUTE FUNCTION prevent_input_change()""")


def downgrade():
    for table in ("record_versions", "jobs", "idempotency_keys", "input_chunks", "imports"):
        op.drop_table(table)
    op.execute("DROP FUNCTION prevent_input_change()")
