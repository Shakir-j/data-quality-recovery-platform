"""Keep historical outcomes and constrain direct links to accepted versions."""
from alembic import op
import sqlalchemy as sa

revision = "0004_reconciliation"
down_revision = "0003_validation"
table = "record_versions"


def upgrade():
    for name in ("duplicates", "conflicts"):
        op.add_column("jobs", sa.Column(name, sa.Integer, nullable=False, server_default="0"))
    op.create_check_constraint("accepted_balance", "jobs",
                               "duplicates >= 0 AND conflicts >= 0 AND duplicates + conflicts <= processed")
    for column in (
        sa.Column("match_hash", sa.LargeBinary),
        sa.Column("related_ordinal", sa.Integer),
        sa.Column("related_valid_from", sa.Integer),
        sa.Column("related_outcome", sa.String(16)),
    ):
        op.add_column(table, column)
    op.drop_constraint("structure_outcome", table, type_="check")
    op.create_check_constraint("structure_outcome", table, """(outcome IN ('processed','wrong_width','valid','invalid') AND match_hash IS NULL)
        OR (outcome IN ('accepted','duplicate','conflict') AND match_hash IS NOT NULL
            AND octet_length(match_hash) = 32)""")
    op.create_check_constraint("direct_match", table, """(outcome IN ('duplicate','conflict') AND related_ordinal IS NOT NULL
            AND related_ordinal < ordinal AND related_valid_from IS NOT NULL
            AND related_valid_from = valid_from AND related_outcome IS NOT NULL
            AND related_outcome = 'accepted')
        OR (outcome NOT IN ('duplicate','conflict') AND related_ordinal IS NULL
            AND related_valid_from IS NULL AND related_outcome IS NULL)""")
    # Include outcome in the FK so a referenced version cannot change eligibility.
    target = ["import_id", "ordinal", "valid_from", "outcome"]
    op.create_unique_constraint("version_outcome", table, target)
    op.create_foreign_key("accepted_target", table, table,
                          ["import_id", "related_ordinal", "related_valid_from", "related_outcome"],
                          target)
    op.create_index("ix_accepted_match", table, ["import_id", "match_hash"],
                    postgresql_where=sa.text("outcome = 'accepted'"))


def downgrade():
    if op.get_bind().scalar(sa.text(
            "SELECT EXISTS(SELECT FROM imports WHERE settings->>'processor' = 'reconciliation-v1')")):
        raise RuntimeError("Cannot downgrade while reconciliation imports exist.")
    op.drop_index("ix_accepted_match", table_name=table)
    op.drop_constraint("accepted_target", table, type_="foreignkey")
    op.drop_constraint("version_outcome", table, type_="unique")
    for name in ("direct_match", "structure_outcome"):
        op.drop_constraint(name, table, type_="check")
    op.create_check_constraint("structure_outcome", table,
                               "outcome IN ('processed','wrong_width','valid','invalid')")
    for name in ("match_hash", "related_ordinal", "related_valid_from", "related_outcome"):
        op.drop_column(table, name)
    op.drop_constraint("accepted_balance", "jobs", type_="check")
    for name in ("duplicates", "conflicts"):
        op.drop_column("jobs", name)
