"""Allow transaction-scoped reclamation after the fixed expiry grace period."""
from alembic import op
import sqlalchemy as sa

revision = "0007_retention"
down_revision = "0006_analysis"


def upgrade():
    # Support reverse FK checks when deleting a complete import with many references.
    op.create_index("ix_reference_cleanup", "record_versions",
                    ["import_id", "related_ordinal", "related_valid_from"],
                    postgresql_where=sa.text("related_ordinal IS NOT NULL"))
    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_input_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE'
                AND current_setting('dqp.reclaim_workspace', true) = OLD.workspace_id::text
                AND EXISTS (SELECT FROM workspaces WHERE id = OLD.workspace_id
                            AND expires_at <= now() - interval '24 hours')
            THEN RETURN OLD; END IF;
            RAISE EXCEPTION 'Uploaded input is immutable';
        END;
        $$
    """)


def downgrade():
    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_input_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Uploaded input is immutable';
        END;
        $$
    """)
    op.drop_index("ix_reference_cleanup", table_name="record_versions")
