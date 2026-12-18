"""Freeze configurations by digest. Historical structural jobs retain null digests."""
from alembic import op
import sqlalchemy as sa

revision = "0003_validation"
down_revision = "0002_csv"


def import_ref():
    return sa.ForeignKeyConstraint(["workspace_id", "import_id"],
                                   ["imports.workspace_id", "imports.id"])


def upgrade():
    op.create_table(
        "import_configs",
        sa.Column("workspace_id", sa.Uuid, nullable=False),
        sa.Column("import_id", sa.Uuid, primary_key=True),
        sa.Column("config_digest", sa.String(64), nullable=False),
        sa.Column("definition", sa.JSON, nullable=False),
        sa.UniqueConstraint("import_id", "config_digest", name="uq_import_digest"),
        import_ref(),
    )
    op.add_column("jobs", sa.Column("config_digest", sa.String(64)))
    op.add_column("jobs", sa.Column("profile", sa.JSON))
    op.create_foreign_key("fk_frozen_config", "jobs", "import_configs",
                          ["import_id", "config_digest"], ["import_id", "config_digest"])
    op.drop_constraint("structure_outcome", "record_versions", type_="check")
    op.create_check_constraint("structure_outcome", "record_versions",
                               "outcome IN ('processed','wrong_width','valid','invalid')")
    op.create_index("ix_record_outcome", "record_versions", ["import_id", "outcome", "ordinal"])
    op.create_table(
        "findings",
        sa.Column("workspace_id", sa.Uuid, nullable=False),
        sa.Column("import_id", sa.Uuid, primary_key=True),
        sa.Column("ordinal", sa.Integer, primary_key=True),
        sa.Column("valid_from", sa.Integer, primary_key=True),
        sa.Column("keys", sa.ARRAY(sa.Text), nullable=False),
        sa.CheckConstraint("cardinality(keys) BETWEEN 1 AND 200", name="bounded_findings"),
        sa.ForeignKeyConstraint(["import_id", "ordinal", "valid_from"],
                                ["record_versions.import_id", "record_versions.ordinal",
                                 "record_versions.valid_from"]),
        import_ref(),
    )
    op.create_index("ix_finding_keys", "findings", ["keys"], postgresql_using="gin")
    op.execute("""
        CREATE FUNCTION protect_frozen_schema() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_TABLE_NAME = 'jobs' THEN
                IF NEW.config_digest IS DISTINCT FROM OLD.config_digest THEN
                    RAISE EXCEPTION 'A job cannot change its schema';
                END IF;
            ELSIF EXISTS (SELECT 1 FROM jobs WHERE import_id = OLD.import_id) THEN
                RAISE EXCEPTION 'Processing has frozen this schema';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""CREATE TRIGGER freeze_definition BEFORE UPDATE ON import_configs
                  FOR EACH ROW EXECUTE FUNCTION protect_frozen_schema()""")
    op.execute("""CREATE TRIGGER freeze_job_digest BEFORE UPDATE OF config_digest ON jobs
                  FOR EACH ROW EXECUTE FUNCTION protect_frozen_schema()""")


def downgrade():
    # A structural worker could silently misinterpret validation-era drafts.
    if op.get_bind().scalar(sa.text(
            "SELECT EXISTS(SELECT FROM imports WHERE settings->>'processor' = 'validation-v1')")):
        raise RuntimeError("Cannot downgrade a database containing validation imports.")
    op.execute("DROP TRIGGER freeze_job_digest ON jobs")
    op.drop_table("findings")
    op.drop_index("ix_record_outcome", table_name="record_versions")
    op.drop_constraint("structure_outcome", "record_versions", type_="check")
    op.create_check_constraint("structure_outcome", "record_versions",
                               "outcome IN ('processed','wrong_width')")
    op.drop_constraint("fk_frozen_config", "jobs", type_="foreignkey")
    op.drop_column("jobs", "profile")
    op.drop_column("jobs", "config_digest")
    op.drop_table("import_configs")
    op.execute("DROP FUNCTION protect_frozen_schema()")
