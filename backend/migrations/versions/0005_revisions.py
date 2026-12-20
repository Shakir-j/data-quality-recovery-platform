"""Sparse versions, immutable accepted anchors and optional JSON scalar types."""
from alembic import op
import sqlalchemy as sa

revision = "0005_revisions"
down_revision = "0004_reconciliation"


def version_checks(revised):
    order = """related_ordinal <> ordinal AND related_valid_from IS NOT NULL
            AND (related_valid_from < valid_from OR (related_valid_from = valid_from AND related_ordinal < ordinal))""" if revised else """
            related_ordinal < ordinal AND related_valid_from IS NOT NULL AND related_valid_from = valid_from"""
    op.drop_constraint("direct_match", "record_versions", type_="check")
    op.drop_constraint("initial_record", "record_versions", type_="check")
    op.create_check_constraint("initial_record", "record_versions",
                               "ordinal > 0 AND empty_cells >= 0 AND valid_from " + (">= 1" if revised else "= 1"))
    op.create_check_constraint("direct_match", "record_versions", f"""
        (outcome IN ('duplicate','conflict') AND related_ordinal IS NOT NULL AND {order}
         AND related_outcome IS NOT NULL AND related_outcome = 'accepted')
        OR (outcome NOT IN ('duplicate','conflict') AND related_ordinal IS NULL
            AND related_valid_from IS NULL AND related_outcome IS NULL)""")


def upgrade():
    op.add_column("record_versions", sa.Column("value_types", sa.JSON))
    op.add_column("jobs", sa.Column("revision", sa.Integer, nullable=False, server_default="1"))
    op.create_check_constraint("bounded_revision", "jobs", "revision BETWEEN 1 AND 101")
    version_checks(True)
    op.create_table("corrections",
        sa.Column("workspace_id", sa.Uuid, nullable=False),
        sa.Column("import_id", sa.Uuid, primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("ordinal", sa.Integer, nullable=False),
        sa.Column("previous_from", sa.Integer, nullable=False),
        sa.Column("request_key", sa.Uuid, nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("previous_stats", sa.JSON, nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), server_default=sa.func.clock_timestamp(), nullable=False),
        sa.UniqueConstraint("workspace_id", "request_key", name="uq_correction_key"),
        sa.CheckConstraint("revision > previous_from AND previous_from >= 1", name="revision_order"),
        sa.ForeignKeyConstraint(["import_id", "ordinal", "previous_from"],
                                ["record_versions.import_id", "record_versions.ordinal", "record_versions.valid_from"]),
        sa.ForeignKeyConstraint(["import_id", "ordinal", "revision"],
                                ["record_versions.import_id", "record_versions.ordinal", "record_versions.valid_from"],
                                deferrable=True, initially="DEFERRED", name="approved_version"),
        sa.ForeignKeyConstraint(["workspace_id", "import_id"], ["imports.workspace_id", "imports.id"]))
    op.execute("""CREATE TRIGGER freeze_corrections BEFORE UPDATE OR DELETE ON corrections
                  FOR EACH ROW EXECUTE FUNCTION prevent_input_change()""")
    op.execute("""
        CREATE FUNCTION guard_revision() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_revision integer;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                IF EXISTS (SELECT FROM jobs WHERE import_id=OLD.import_id AND status='completed') THEN
                    RAISE EXCEPTION 'Published values are immutable' USING ERRCODE='23514';
                END IF;
                IF TG_OP='DELETE' THEN RETURN OLD; END IF;
            END IF;
            SELECT revision INTO current_revision FROM jobs
                WHERE import_id=NEW.import_id AND status='completed';
            IF TG_TABLE_NAME='corrections' THEN
                IF current_revision IS NULL OR NEW.revision <> current_revision+1 OR NOT EXISTS (
                    SELECT FROM record_versions v JOIN imports i ON i.id=v.import_id
                    WHERE v.import_id=NEW.import_id AND v.ordinal=NEW.ordinal
                      AND v.valid_from=NEW.previous_from AND v.outcome IN ('invalid','conflict')
                      AND i.settings->>'processor'='reconciliation-v1'
                      AND json_array_length(v.fields)=json_array_length(i.columns)
                      AND NOT EXISTS (SELECT FROM record_versions newer WHERE newer.import_id=v.import_id
                          AND newer.ordinal=v.ordinal AND newer.valid_from>v.valid_from)
                ) THEN RAISE EXCEPTION 'Ineligible correction' USING ERRCODE='23514'; END IF;
            ELSIF current_revision IS NOT NULL OR NEW.valid_from <> 1 THEN
                IF current_revision IS NULL OR NEW.valid_from <> current_revision+1 OR NOT EXISTS (
                    SELECT FROM corrections WHERE import_id=NEW.import_id AND ordinal=NEW.ordinal
                        AND revision=NEW.valid_from
                ) THEN RAISE EXCEPTION 'Missing approval' USING ERRCODE='23514'; END IF;
            END IF;
            RETURN NEW;
        END $$""")
    for table in ("corrections", "record_versions", "findings"):
        events = "INSERT" if table == "corrections" else "INSERT OR UPDATE OR DELETE"
        op.execute(f"CREATE TRIGGER guard_revision BEFORE {events} ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION guard_revision()")
    op.execute("""
        CREATE FUNCTION require_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.revision <> OLD.revision+1 OR OLD.status <> 'completed' OR NEW.status <> 'completed'
               OR NOT EXISTS (SELECT FROM corrections WHERE import_id=NEW.import_id AND revision=NEW.revision)
            THEN RAISE EXCEPTION 'Revision requires approval' USING ERRCODE='23514'; END IF;
            RETURN NEW;
        END $$""")
    op.execute("CREATE TRIGGER require_receipt BEFORE UPDATE OF revision ON jobs "
               "FOR EACH ROW EXECUTE FUNCTION require_receipt()")
    op.execute("""
        CREATE FUNCTION check_publication() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NOT EXISTS (SELECT FROM jobs WHERE import_id=NEW.import_id
                           AND revision>=NEW.revision AND status='completed') THEN
                RAISE EXCEPTION 'Unpublished correction' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("CREATE CONSTRAINT TRIGGER check_publication AFTER INSERT ON corrections "
               "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_publication()")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM corrections)")):
        raise RuntimeError("Cannot discard published revisions.")
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM imports WHERE settings->>'parser'='flat-json-v1')")):
        raise RuntimeError("Cannot discard JSON source types.")
    op.execute("DROP TRIGGER check_publication ON corrections")
    op.execute("DROP FUNCTION check_publication()")
    op.execute("DROP TRIGGER require_receipt ON jobs")
    op.execute("DROP FUNCTION require_receipt()")
    for table in ("corrections", "record_versions", "findings"):
        op.execute(f"DROP TRIGGER guard_revision ON {table}")
    op.execute("DROP FUNCTION guard_revision()")
    op.drop_table("corrections")
    version_checks(False)
    op.drop_column("record_versions", "value_types")
    op.drop_constraint("bounded_revision", "jobs", type_="check")
    op.drop_column("jobs", "revision")
