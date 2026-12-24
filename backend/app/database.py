import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from .config import Settings

HEAD = "0009_repairs"
metadata = sa.MetaData()
datasets = sa.Table(
    "datasets", metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("workspace_id", sa.Uuid, sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    sa.Column("name", sa.String(80), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.clock_timestamp(), nullable=False),
    sa.UniqueConstraint("workspace_id", "id"),
    sa.UniqueConstraint("workspace_id", "name"),
)
links = sa.Table(
    "dataset_imports", metadata,
    sa.Column("import_id", sa.Uuid, primary_key=True),
    sa.Column("workspace_id", sa.Uuid, nullable=False),
    sa.Column("dataset_id", sa.Uuid, nullable=False),
    sa.ForeignKeyConstraint(["workspace_id", "import_id"], ["imports.workspace_id", "imports.id"], ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["workspace_id", "dataset_id"], ["datasets.workspace_id", "datasets.id"], ondelete="CASCADE"),
    sa.Index("ix_dataset_history", "workspace_id", "dataset_id"),
)
templates = sa.Table(
    "template_versions", metadata,
    sa.Column("workspace_id", sa.Uuid, sa.ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("name", sa.String(80), primary_key=True),
    sa.Column("version", sa.Integer, primary_key=True),
    sa.Column("definition", sa.JSON, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.clock_timestamp(), nullable=False),
    sa.CheckConstraint("version > 0", name="positive_template_version"),
)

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


def import_ref():
    return sa.ForeignKeyConstraint(["workspace_id", "import_id"],
                                   ["imports.workspace_id", "imports.id"])


imports = sa.Table(
    "imports", metadata,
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
    sa.Index("ix_import_history", "workspace_id", "created_at", "id"),
)

chunks = sa.Table(
    "input_chunks", metadata,
    sa.Column("workspace_id", sa.Uuid, nullable=False),
    sa.Column("import_id", sa.Uuid, primary_key=True),
    sa.Column("sequence", sa.Integer, primary_key=True),
    sa.Column("payload", sa.LargeBinary, nullable=False),
    sa.CheckConstraint("sequence BETWEEN 0 AND 15 AND octet_length(payload) BETWEEN 1 AND 262144",
                       name="bounded_chunk"),
    import_ref(),
)

receipts = sa.Table(
    "idempotency_keys", metadata,
    sa.Column("workspace_id", sa.Uuid, primary_key=True),
    sa.Column("operation", sa.String(24), primary_key=True),
    sa.Column("key", sa.Uuid, primary_key=True),
    sa.Column("request_digest", sa.String(64), nullable=False),
    sa.Column("import_id", sa.Uuid, nullable=False),
    import_ref(),
)

configs = sa.Table(
    "import_configs", metadata,
    sa.Column("workspace_id", sa.Uuid, nullable=False),
    sa.Column("import_id", sa.Uuid, primary_key=True),
    sa.Column("config_digest", sa.String(64), nullable=False),
    sa.Column("definition", sa.JSON, nullable=False),
    sa.UniqueConstraint("import_id", "config_digest", name="uq_import_digest"),
    import_ref(),
)

jobs = sa.Table(
    "jobs", metadata,
    sa.Column("workspace_id", sa.Uuid, nullable=False),
    sa.Column("import_id", sa.Uuid, primary_key=True),
    sa.Column("status", sa.String(16), nullable=False),
    sa.Column("revision", sa.Integer, nullable=False, server_default="1"),
    sa.CheckConstraint("revision BETWEEN 1 AND 101", name="bounded_revision"),
    sa.Column("checkpoint", sa.Integer, nullable=False, server_default="0"),
    sa.Column("processed", sa.Integer, nullable=False, server_default="0"),
    sa.Column("rejected", sa.Integer, nullable=False, server_default="0"),
    sa.Column("attempt", sa.Integer, nullable=False, server_default="0"),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column("error", sa.Text),
    sa.Column("config_digest", sa.String(64)),
    sa.Column("profile", sa.JSON),
    sa.Column("duplicates", sa.Integer, nullable=False, server_default="0"),
    sa.Column("conflicts", sa.Integer, nullable=False, server_default="0"),
    sa.CheckConstraint("duplicates >= 0 AND conflicts >= 0 AND duplicates + conflicts <= processed",
                       name="accepted_balance"),
    sa.ForeignKeyConstraint(["import_id", "config_digest"],
                            ["import_configs.import_id", "import_configs.config_digest"],
                            name="fk_frozen_config"),
    sa.CheckConstraint("status IN ('queued','running','interrupted','completed','failed')",
                       name="job_state"),
    sa.CheckConstraint("checkpoint = processed + rejected AND processed >= 0 AND rejected >= 0",
                       name="reconciled_counts"),
    sa.Index("ix_job_selection", "status", "updated_at"),
    import_ref(),
)

versions = sa.Table(
    "record_versions", metadata,
    sa.Column("workspace_id", sa.Uuid, nullable=False),
    sa.Column("import_id", sa.Uuid, primary_key=True),
    sa.Column("ordinal", sa.Integer, primary_key=True),
    sa.Column("valid_from", sa.Integer, primary_key=True),
    sa.Column("fields", sa.JSON, nullable=False),
    sa.Column("outcome", sa.String(16), nullable=False),
    sa.Column("empty_cells", sa.Integer, nullable=False),
    sa.CheckConstraint("ordinal > 0 AND valid_from >= 1 AND empty_cells >= 0", name="initial_record"),
    sa.Column("value_types", sa.JSON),
    sa.Column("match_hash", sa.LargeBinary),
    sa.Column("related_ordinal", sa.Integer),
    sa.Column("related_valid_from", sa.Integer),
    sa.Column("related_outcome", sa.String(16)),
    sa.CheckConstraint("""(outcome IN ('processed','wrong_width','valid','invalid') AND match_hash IS NULL)
        OR (outcome IN ('accepted','duplicate','conflict') AND match_hash IS NOT NULL
            AND octet_length(match_hash) = 32)""", name="structure_outcome"),
    sa.CheckConstraint("""(outcome IN ('duplicate','conflict') AND related_ordinal IS NOT NULL
            AND related_ordinal <> ordinal AND related_valid_from IS NOT NULL
            AND (related_valid_from < valid_from OR (related_valid_from = valid_from AND related_ordinal < ordinal)) AND related_outcome IS NOT NULL
            AND related_outcome = 'accepted')
        OR (outcome NOT IN ('duplicate','conflict') AND related_ordinal IS NULL
            AND related_valid_from IS NULL AND related_outcome IS NULL)""", name="direct_match"),
    sa.UniqueConstraint("import_id", "ordinal", "valid_from", "outcome", name="version_outcome"),
    sa.ForeignKeyConstraint(["import_id", "related_ordinal", "related_valid_from", "related_outcome"],
                            ["record_versions.import_id", "record_versions.ordinal",
                             "record_versions.valid_from", "record_versions.outcome"],
                            name="accepted_target"),
    sa.Index("ix_accepted_match", "import_id", "match_hash",
             postgresql_where=sa.text("outcome = 'accepted'")),
    sa.Index("ix_record_outcome", "import_id", "outcome", "ordinal"),
    sa.Index("ix_changed_revision", "import_id", "valid_from", "ordinal",
             postgresql_where=sa.text("valid_from > 1")),
    sa.Index("ix_reference_cleanup", "import_id", "related_ordinal", "related_valid_from",
             postgresql_where=sa.text("related_ordinal IS NOT NULL")),
    import_ref(),
)

corrections = sa.Table(
    "corrections", metadata,
    sa.Column("workspace_id", sa.Uuid, nullable=False),
    sa.Column("import_id", sa.Uuid, primary_key=True),
    sa.Column("revision", sa.Integer, primary_key=True),
    sa.Column("ordinal", sa.Integer, nullable=False),
    sa.Column("previous_from", sa.Integer, nullable=False),
    sa.Column("request_key", sa.Uuid, nullable=False),
    sa.Column("request_digest", sa.String(64), nullable=False),
    sa.Column("previous_stats", sa.JSON, nullable=False),
    sa.Column("members", JSONB(none_as_null=True)),
    sa.Column("reverses", sa.Integer),
    sa.ForeignKeyConstraint(["import_id", "reverses"], ["corrections.import_id", "corrections.revision"],
                            name="reversed_receipt"),
    sa.UniqueConstraint("import_id", "reverses", name="reverse_once"),
    sa.CheckConstraint("reverses IS NULL OR (members IS NOT NULL AND reverses < revision)", name="reverse_prior"),
    sa.Column("approved_at", sa.DateTime(timezone=True), server_default=sa.func.clock_timestamp(), nullable=False),
    sa.UniqueConstraint("workspace_id", "request_key", name="uq_correction_key"),
    sa.CheckConstraint("revision > previous_from AND previous_from >= 1", name="revision_order"),
    sa.ForeignKeyConstraint(["import_id", "ordinal", "previous_from"],
                            ["record_versions.import_id", "record_versions.ordinal", "record_versions.valid_from"]),
    sa.ForeignKeyConstraint(["import_id", "ordinal", "revision"],
                            ["record_versions.import_id", "record_versions.ordinal", "record_versions.valid_from"],
                            deferrable=True, initially="DEFERRED", name="approved_version"),
    import_ref(),
)

findings = sa.Table(
    "findings", metadata,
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
    sa.Index("ix_finding_keys", "keys", postgresql_using="gin"),
)


analysis = sa.Table(
    "analysis", metadata,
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
    import_ref(),
    sa.Index("ix_active_analysis", "import_id", unique=True,
             postgresql_where=sa.text("status IN ('queued','running','retry')")),
)


def make_engine(settings: Settings):
    return sa.create_engine(
        settings.database, pool_pre_ping=True, pool_size=3, max_overflow=0,
        pool_timeout=3, hide_parameters=True,
        pool_recycle=240 if settings.production else -1,
        connect_args={"connect_timeout": 10 if settings.production else 3,
                      "options": "-c statement_timeout=5000 -c idle_in_transaction_session_timeout=30000"},
    )


def ready(conn):
    if conn.scalar(sa.text("SELECT to_regclass('alembic_version')")) is None:
        return False
    if conn.scalars(sa.text("SELECT version_num FROM alembic_version")).all() != [HEAD]:
        return False
    for table in metadata.sorted_tables:
        conn.execute(sa.select(table).limit(0))
    return True
