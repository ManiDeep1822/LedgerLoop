"""ERP-G Hindsight organizational intelligence, anomalies, and assistant audit.

Revision ID: 0007_erp_g
Revises: 0006_erp_f
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007_erp_g"
down_revision: str | Sequence[str] | None = "0006_erp_f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ERP_G_TABLES = ["memory_events", "anomaly_findings", "assistant_queries"]


def upgrade() -> None:
    op.create_table(
        "memory_events",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("module", sa.String(), nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("source_entity_type", sa.String(), nullable=False),
        sa.Column("source_entity_id", sa.String(), nullable=False),
        sa.Column("observed_problem", sa.String(), nullable=False),
        sa.Column("verified_decision", sa.String(), nullable=False),
        sa.Column("reasoning", sa.String(), nullable=False),
        sa.Column("policy_version", sa.String(), nullable=False),
        sa.Column("tax_rule_version", sa.String(), nullable=True),
        sa.Column("hindsight_document_id", sa.String(), nullable=False),
        sa.Column("hindsight_operation_id", sa.String(), nullable=True),
        sa.Column("retention_status", sa.String(), nullable=False),
        sa.Column("supersession_status", sa.String(), nullable=False),
        sa.Column("superseded_by_id", sa.String(), nullable=True),
        sa.Column("created_by_user_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "id", name="uq_mem_ev_org_id"),
        sa.UniqueConstraint("org_id", "hindsight_document_id", name="uq_mem_ev_org_doc"),
    )
    op.create_index("ix_memory_events_org_id", "memory_events", ["org_id"])
    op.create_index("ix_memory_events_module", "memory_events", ["module"])
    op.create_index("ix_memory_events_status", "memory_events", ["supersession_status"])

    op.create_table(
        "anomaly_findings",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("finding_type", sa.String(), nullable=False),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("entity_type", sa.String(), nullable=False),
        sa.Column("entity_id", sa.String(), nullable=False),
        sa.Column("detection_method", sa.String(), nullable=False),
        sa.Column("explanation", sa.String(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("hindsight_context", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("reviewed_by_user_id", sa.String(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "id", name="uq_anom_org_id"),
    )
    op.create_index("ix_anomaly_findings_org_id", "anomaly_findings", ["org_id"])
    op.create_index("ix_anomaly_findings_status", "anomaly_findings", ["status"])

    op.create_table(
        "assistant_queries",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("actor_user_id", sa.String(), nullable=False),
        sa.Column("question", sa.String(), nullable=False),
        sa.Column("answer_markdown", sa.String(), nullable=False),
        sa.Column("citations_json", sa.JSON(), nullable=False),
        sa.Column("hindsight_memory_ids", sa.JSON(), nullable=False),
        sa.Column("model_used", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assistant_queries_org_id", "assistant_queries", ["org_id"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in ERP_G_TABLES:
            op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;")
            op.execute(
                f"""
                CREATE POLICY tenant_isolation_policy ON {tbl}
                USING (
                    NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                    AND org_id = current_setting('app.current_org_id', true)
                )
                WITH CHECK (
                    NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                    AND org_id = current_setting('app.current_org_id', true)
                );
                """
            )
            op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tbl} TO ledgerloop_app;")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in reversed(ERP_G_TABLES):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {tbl};")

    for tbl in reversed(ERP_G_TABLES):
        op.drop_table(tbl)
