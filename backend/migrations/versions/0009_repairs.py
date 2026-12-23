"""One protected publication per reviewed set. Preserve legacy single receipts."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009_repairs"
down_revision = "0008_monitoring"


def swap(upgrading):
    # Switch both guards in the same transactional DDL unit. Preserve the exact old
    # functions for downgrade, including their original error codes.
    for table in ("corrections", "record_versions", "findings"):
        op.execute(f"DROP TRIGGER guard_revision ON {table}")
    op.execute("DROP TRIGGER require_receipt ON jobs")
    for name in ("guard_revision", "require_receipt"):
        if upgrading:
            op.execute(f"ALTER FUNCTION {name}() RENAME TO {name}_0005")
        else:
            op.execute(f"DROP FUNCTION {name}()")
            op.execute(f"ALTER FUNCTION {name}_0005() RENAME TO {name}")
    if upgrading:
        op.execute(GUARD)
        op.execute(PUBLISH)
    for table in ("corrections", "record_versions", "findings"):
        events = "INSERT" if table == "corrections" else "INSERT OR UPDATE OR DELETE"
        op.execute(f"CREATE TRIGGER guard_revision BEFORE {events} ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION guard_revision()")
    op.execute("CREATE TRIGGER require_receipt BEFORE UPDATE OF revision ON jobs "
               "FOR EACH ROW EXECUTE FUNCTION require_receipt()")


def upgrade():
    op.add_column("corrections", sa.Column("members", JSONB()))
    op.add_column("corrections", sa.Column("reverses", sa.Integer))
    op.create_foreign_key("reversed_receipt", "corrections", "corrections",
                          ["import_id", "reverses"], ["import_id", "revision"])
    op.create_unique_constraint("reverse_once", "corrections", ["import_id", "reverses"])
    op.create_check_constraint("reverse_prior", "corrections",
                               "reverses IS NULL OR (members IS NOT NULL AND reverses < revision)")
    op.create_index("ix_changed_revision", "record_versions", ["import_id", "valid_from", "ordinal"],
                    postgresql_where=sa.text("valid_from > 1"))
    swap(True)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM corrections WHERE members IS NOT NULL)")):
        raise RuntimeError("Cannot discard reviewed repairs.")
    swap(False)
    op.drop_index("ix_changed_revision", table_name="record_versions")
    for name, kind in (("reverse_prior", "check"), ("reverse_once", "unique"), ("reversed_receipt", "foreignkey")):
        op.drop_constraint(name, "corrections", type_=kind)
    op.drop_column("corrections", "reverses")
    op.drop_column("corrections", "members")


GUARD = """
CREATE FUNCTION guard_revision() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    current_revision integer;
    receipt corrections%ROWTYPE;
    selected jsonb;
    source_set jsonb;
    n integer;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        IF EXISTS (SELECT FROM jobs WHERE import_id=OLD.import_id AND status='completed') THEN
            RAISE EXCEPTION 'Published values are immutable' USING ERRCODE='23514';
        END IF;
        IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    END IF;
    SELECT revision INTO current_revision FROM jobs
        WHERE import_id=NEW.import_id AND status='completed' FOR UPDATE;
    IF TG_TABLE_NAME='corrections' THEN
        selected := coalesce(NEW.members, jsonb_build_object(NEW.ordinal, jsonb_build_array(NEW.previous_from,'manual')));
        SELECT count(*) INTO n FROM jsonb_object_keys(selected);
        IF current_revision IS NULL OR NEW.revision <> current_revision+1 OR n NOT BETWEEN 1 AND 200
            OR (selected->(NEW.ordinal::text)->>0)::int IS DISTINCT FROM NEW.previous_from
            OR n <> (
                SELECT count(*) FROM jsonb_each(selected) m
                JOIN record_versions v ON v.import_id=NEW.import_id AND v.ordinal=m.key::int
                     AND v.valid_from=(m.value->>0)::int
                JOIN imports i ON i.id=v.import_id
                WHERE v.ordinal::text=m.key AND i.settings->>'processor'='reconciliation-v1'
                  AND json_array_length(v.fields)=json_array_length(i.columns)
                  AND (v.outcome IN ('invalid','conflict') OR NEW.reverses IS NOT NULL)
                  AND NOT EXISTS (SELECT FROM record_versions x WHERE x.import_id=v.import_id
                                  AND x.ordinal=v.ordinal AND x.valid_from>v.valid_from)
            ) THEN RAISE EXCEPTION 'Ineligible correction set' USING ERRCODE='23514'; END IF;
        IF NEW.reverses IS NOT NULL THEN
            SELECT coalesce(members, jsonb_build_object(ordinal, jsonb_build_array(previous_from,'manual')))
                INTO source_set FROM corrections WHERE import_id=NEW.import_id
                AND revision=NEW.reverses AND reverses IS NULL;
            IF source_set IS NULL OR n <> (SELECT count(*) FROM jsonb_object_keys(source_set))
               OR EXISTS (SELECT FROM jsonb_each(selected) m WHERE NOT (source_set ? m.key)
                          OR (m.value->>0)::int <> NEW.reverses)
               OR EXISTS (SELECT FROM record_versions d WHERE d.import_id=NEW.import_id
                   AND d.related_valid_from=NEW.reverses AND NOT (selected ? d.ordinal::text)
                   AND NOT EXISTS (SELECT FROM record_versions x WHERE x.import_id=d.import_id
                       AND x.ordinal=d.ordinal AND x.valid_from>d.valid_from))
            THEN RAISE EXCEPTION 'Unsafe reversal' USING ERRCODE='23514'; END IF;
        END IF;
    ELSIF current_revision IS NOT NULL OR NEW.valid_from <> 1 THEN
        SELECT * INTO receipt FROM corrections WHERE import_id=NEW.import_id AND revision=NEW.valid_from;
        IF current_revision IS NULL OR NEW.valid_from <> current_revision+1 OR receipt.revision IS NULL
            OR NOT coalesce(receipt.members ? NEW.ordinal::text, receipt.ordinal=NEW.ordinal)
        THEN RAISE EXCEPTION 'Missing approval' USING ERRCODE='23514'; END IF;
        IF TG_TABLE_NAME='record_versions' THEN
            IF NEW.related_ordinal IS NOT NULL AND EXISTS (
                SELECT FROM record_versions x WHERE x.import_id=NEW.import_id
                AND x.ordinal=NEW.related_ordinal AND x.valid_from>NEW.related_valid_from)
            THEN RAISE EXCEPTION 'Inactive reference' USING ERRCODE='23514'; END IF;
            IF receipt.reverses IS NOT NULL AND NOT EXISTS (
                SELECT FROM corrections c JOIN record_versions v ON v.import_id=c.import_id
                AND v.ordinal=NEW.ordinal AND v.valid_from=coalesce(
                    (c.members->(NEW.ordinal::text)->>0)::int,c.previous_from)
                WHERE c.import_id=NEW.import_id AND c.revision=receipt.reverses
                  AND v.fields::jsonb=NEW.fields::jsonb AND v.outcome=NEW.outcome
                  AND v.value_types::jsonb IS NOT DISTINCT FROM NEW.value_types::jsonb
                  AND v.related_ordinal IS NOT DISTINCT FROM NEW.related_ordinal
                  AND v.related_valid_from IS NOT DISTINCT FROM NEW.related_valid_from
                  AND v.match_hash IS NOT DISTINCT FROM NEW.match_hash AND v.empty_cells=NEW.empty_cells
            ) THEN RAISE EXCEPTION 'Reversal must restore prior version' USING ERRCODE='23514'; END IF;
        END IF;
    END IF;
    RETURN NEW;
END $$"""


PUBLISH = """
CREATE FUNCTION require_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r corrections%ROWTYPE;
BEGIN
    SELECT * INTO r FROM corrections WHERE import_id=NEW.import_id AND revision=NEW.revision;
    IF NEW.revision <> OLD.revision+1 OR OLD.status <> 'completed' OR NEW.status <> 'completed'
        OR r.revision IS NULL OR (SELECT count(*) FROM record_versions
            WHERE import_id=NEW.import_id AND valid_from=NEW.revision AND valid_from>1)
          <> (CASE WHEN r.members IS NULL THEN 1 ELSE (SELECT count(*) FROM jsonb_object_keys(r.members)) END)
        OR EXISTS (SELECT FROM record_versions v LEFT JOIN findings f USING(import_id,ordinal,valid_from)
                   WHERE v.import_id=NEW.import_id AND v.valid_from=NEW.revision AND v.valid_from>1
                     AND ((v.outcome='invalid') <> (f.ordinal IS NOT NULL)))
    THEN RAISE EXCEPTION 'Revision requires complete approval' USING ERRCODE='23514'; END IF;
    RETURN NEW;
END $$"""
