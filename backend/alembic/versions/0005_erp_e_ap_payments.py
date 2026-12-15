"""ERP-E accounts payable subledger, approval workflows, and payment management.

Revision ID: 0005_erp_e
Revises: 0004_erp_d
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_erp_e"
down_revision: str | Sequence[str] | None = "0004_erp_d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ERP_E_TABLES = [
    "approval_workflows",
    "approval_workflow_versions",
    "approval_steps",
    "approval_instances",
    "approval_decisions",
    "delegations",
    "payables",
    "payable_adjustments",
    "payment_batches",
    "payment_items",
    "payment_allocations",
    "payment_reservations",
    "payment_exports",
    "settlement_evidences",
]


def upgrade() -> None:
    # Separate explicit P2P state columns on invoices
    op.add_column(
        "invoices",
        sa.Column("tax_review_status", sa.String(), nullable=False, server_default="pending"),
    )
    op.add_column(
        "invoices",
        sa.Column("exception_status", sa.String(), nullable=False, server_default="none"),
    )
    op.add_column(
        "invoices",
        sa.Column("approval_status", sa.String(), nullable=False, server_default="not_submitted"),
    )
    op.add_column(
        "invoices",
        sa.Column("posting_status", sa.String(), nullable=False, server_default="unposted"),
    )
    op.add_column(
        "invoices",
        sa.Column("payment_status", sa.String(), nullable=False, server_default="unpaid"),
    )
    op.add_column(
        "invoices",
        sa.Column("settlement_status", sa.String(), nullable=False, server_default="unsettled"),
    )
    op.add_column(
        "invoices",
        sa.Column("approved_amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.add_column("invoices", sa.Column("posted_journal_id", sa.String(), nullable=True))
    op.add_column(
        "invoices",
        sa.Column("department", sa.String(), nullable=False, server_default="general"),
    )
    op.add_column(
        "invoices",
        sa.Column("cost_center", sa.String(), nullable=False, server_default="default"),
    )

    op.create_table(
        "approval_workflows",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=False, server_default=""),
        sa.Column("active_version_id", sa.String(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_awf_org_id"),
        sa.UniqueConstraint("org_id", "name", name="uq_awf_org_name"),
    )
    op.create_index("ix_awf_org_id", "approval_workflows", ["org_id"])

    op.create_table(
        "approval_workflow_versions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("workflow_id", sa.String(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(), nullable=False, server_default="draft"),
        sa.Column("min_amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("max_amount_paise", sa.BigInteger(), nullable=True),
        sa.Column("department", sa.String(), nullable=False, server_default="any"),
        sa.Column("cost_center", sa.String(), nullable=False, server_default="any"),
        sa.Column(
            "require_maker_checker", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("created_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_awfv_org_id"),
        sa.ForeignKeyConstraint(
            ["org_id", "workflow_id"],
            ["approval_workflows.org_id", "approval_workflows.id"],
            name="fk_awfv_org_wf",
        ),
    )
    op.create_index("ix_awfv_org_id", "approval_workflow_versions", ["org_id"])

    op.create_table(
        "approval_steps",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("workflow_version_id", sa.String(), nullable=False),
        sa.Column("step_order", sa.Integer(), nullable=False),
        sa.Column("required_role", sa.String(), nullable=False),
        sa.Column("min_amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("sla_hours", sa.Integer(), nullable=False, server_default="48"),
        sa.Column("escalate_to_role", sa.String(), nullable=False, server_default="FINANCE_ADMIN"),
        sa.ForeignKeyConstraint(
            ["org_id", "workflow_version_id"],
            ["approval_workflow_versions.org_id", "approval_workflow_versions.id"],
            name="fk_astep_org_wfv",
        ),
    )
    op.create_index("ix_astep_org_id", "approval_steps", ["org_id"])

    op.create_table(
        "approval_instances",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("invoice_id", sa.String(), nullable=False),
        sa.Column("workflow_version_id", sa.String(), nullable=False),
        sa.Column("current_step_order", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("material_hash", sa.String(), nullable=False),
        sa.Column("submitted_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_ains_org_id"),
        sa.ForeignKeyConstraint(
            ["org_id", "invoice_id"],
            ["invoices.org_id", "invoices.id"],
            name="fk_ains_org_invoice",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "workflow_version_id"],
            ["approval_workflow_versions.org_id", "approval_workflow_versions.id"],
            name="fk_ains_org_wfv",
        ),
    )
    op.create_index("ix_ains_org_id", "approval_instances", ["org_id"])

    op.create_table(
        "approval_decisions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("instance_id", sa.String(), nullable=False),
        sa.Column("step_order", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("delegated_from_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decision", sa.String(), nullable=False),
        sa.Column("comment", sa.String(), nullable=False, server_default=""),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "instance_id"],
            ["approval_instances.org_id", "approval_instances.id"],
            name="fk_adec_org_ins",
        ),
    )
    op.create_index("ix_adec_org_id", "approval_decisions", ["org_id"])

    op.create_table(
        "delegations",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("delegator_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("delegate_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role_scope", sa.String(), nullable=False, server_default="AP_LEAD"),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_deleg_org_id", "delegations", ["org_id"])

    op.create_table(
        "payables",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("invoice_id", sa.String(), nullable=False),
        sa.Column("vendor_id", sa.String(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False, server_default="INR"),
        sa.Column("original_amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("approved_amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("posted_liability_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("tax_withheld_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("adjustment_net_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("reserved_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("settled_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("outstanding_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("disputed_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("posted_journal_id", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False, server_default="open"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_pay_org_id"),
        sa.UniqueConstraint("org_id", "invoice_id", name="uq_pay_org_invoice"),
        sa.ForeignKeyConstraint(
            ["org_id", "invoice_id"],
            ["invoices.org_id", "invoices.id"],
            name="fk_pay_org_invoice",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_pay_org_vendor",
        ),
        sa.CheckConstraint(
            "reserved_paise >= 0 AND settled_paise >= 0 AND outstanding_paise >= 0",
            name="ck_pay_nonneg",
        ),
    )
    op.create_index("ix_payables_org_id", "payables", ["org_id"])

    op.create_table(
        "payable_adjustments",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("payable_id", sa.String(), nullable=False),
        sa.Column("adjustment_type", sa.String(), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("journal_id", sa.String(), nullable=True),
        sa.Column("reason", sa.String(), nullable=False, server_default=""),
        sa.Column("created_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "payable_id"],
            ["payables.org_id", "payables.id"],
            name="fk_padj_org_payable",
        ),
    )
    op.create_index("ix_padj_org_id", "payable_adjustments", ["org_id"])

    op.create_table(
        "payment_batches",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("batch_number", sa.String(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False, server_default="INR"),
        sa.Column("total_amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(), nullable=False, server_default="draft"),
        sa.Column("frozen_hash", sa.String(), nullable=True),
        sa.Column("maker_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("checker_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("authorized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("exported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_pbatch_org_id"),
        sa.UniqueConstraint("org_id", "batch_number", name="uq_pbatch_org_num"),
    )
    op.create_index("ix_pbatch_org_id", "payment_batches", ["org_id"])

    op.create_table(
        "payment_items",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("batch_id", sa.String(), nullable=False),
        sa.Column("payable_id", sa.String(), nullable=False),
        sa.Column("vendor_id", sa.String(), nullable=False),
        sa.Column("authorized_bank_masked", sa.String(), nullable=False, server_default=""),
        sa.Column("authorized_bank_ifsc", sa.String(), nullable=False, server_default=""),
        sa.Column("allocated_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("payment_reference", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("failure_reason", sa.String(), nullable=False, server_default=""),
        sa.UniqueConstraint("org_id", "id", name="uq_pitem_org_id"),
        sa.UniqueConstraint("org_id", "payment_reference", name="uq_pitem_org_ref"),
        sa.ForeignKeyConstraint(
            ["org_id", "batch_id"],
            ["payment_batches.org_id", "payment_batches.id"],
            name="fk_pitem_org_batch",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "payable_id"],
            ["payables.org_id", "payables.id"],
            name="fk_pitem_org_payable",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_pitem_org_vendor",
        ),
    )
    op.create_index("ix_pitem_org_id", "payment_items", ["org_id"])

    op.create_table(
        "payment_allocations",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("payable_id", sa.String(), nullable=False),
        sa.Column("payment_item_id", sa.String(), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(), nullable=False, server_default="allocated"),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "idempotency_key", name="uq_palloc_org_idem"),
        sa.ForeignKeyConstraint(
            ["org_id", "payable_id"],
            ["payables.org_id", "payables.id"],
            name="fk_palloc_org_payable",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "payment_item_id"],
            ["payment_items.org_id", "payment_items.id"],
            name="fk_palloc_org_pitem",
        ),
    )
    op.create_index("ix_palloc_org_id", "payment_allocations", ["org_id"])

    op.create_table(
        "payment_reservations",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("payable_id", sa.String(), nullable=False),
        sa.Column("payment_item_id", sa.String(), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(), nullable=False, server_default="active"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["org_id", "payable_id"],
            ["payables.org_id", "payables.id"],
            name="fk_pres_org_payable",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "payment_item_id"],
            ["payment_items.org_id", "payment_items.id"],
            name="fk_pres_org_pitem",
        ),
    )
    op.create_index("ix_pres_org_id", "payment_reservations", ["org_id"])

    op.create_table(
        "payment_exports",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("batch_id", sa.String(), nullable=False),
        sa.Column("export_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("format_code", sa.String(), nullable=False, server_default="generic_csv_demo"),
        sa.Column("sha256_checksum", sa.String(), nullable=False),
        sa.Column("file_content_csv", sa.String(), nullable=False, server_default=""),
        sa.Column("exported_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "batch_id"],
            ["payment_batches.org_id", "payment_batches.id"],
            name="fk_pexp_org_batch",
        ),
    )
    op.create_index("ix_pexp_org_id", "payment_exports", ["org_id"])

    op.create_table(
        "settlement_evidences",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("batch_id", sa.String(), nullable=False),
        sa.Column("payment_item_id", sa.String(), nullable=False),
        sa.Column("settlement_date", sa.Date(), nullable=False),
        sa.Column("utr_reference", sa.String(), nullable=False),
        sa.Column("confirmed_amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("evidence_note", sa.String(), nullable=False, server_default=""),
        sa.Column("status", sa.String(), nullable=False, server_default="verified"),
        sa.Column("journal_id", sa.String(), nullable=True),
        sa.Column("verified_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "idempotency_key", name="uq_settle_org_idem"),
        sa.ForeignKeyConstraint(
            ["org_id", "batch_id"],
            ["payment_batches.org_id", "payment_batches.id"],
            name="fk_settle_org_batch",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "payment_item_id"],
            ["payment_items.org_id", "payment_items.id"],
            name="fk_settle_org_pitem",
        ),
    )
    op.create_index("ix_settle_org_id", "settlement_evidences", ["org_id"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in ERP_E_TABLES:
            op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;")
            op.execute(
                f"""
                CREATE POLICY tenant_isolation_policy ON {tbl}
                USING (org_id = NULLIF(current_setting('app.current_org_id', true), ''))
                WITH CHECK (org_id = NULLIF(current_setting('app.current_org_id', true), ''));
                """
            )
            op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tbl} TO ledgerloop_app;")

        # Immutable active approval workflow versions (only active -> superseded allowed)
        op.execute(
            """
            CREATE OR REPLACE FUNCTION fn_enforce_awfv_immutability()
            RETURNS TRIGGER AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    IF OLD.status IN ('active', 'superseded') THEN
                        RAISE EXCEPTION 'Active/superseded workflow version % cannot be deleted',
                            OLD.id;
                    END IF;
                    RETURN OLD;
                END IF;
                IF OLD.status = 'superseded' THEN
                    RAISE EXCEPTION 'Superseded workflow version % is immutable', OLD.id;
                END IF;
                IF OLD.status = 'active' THEN
                    IF NEW.status = 'superseded'
                       AND NEW.min_amount_paise = OLD.min_amount_paise
                       AND NEW.department = OLD.department
                       AND NEW.cost_center = OLD.cost_center THEN
                        RETURN NEW;
                    END IF;
                    RAISE EXCEPTION 'Active workflow version % is immutable', OLD.id;
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;

            CREATE TRIGGER trg_awfv_immutability
            BEFORE UPDATE OR DELETE ON approval_workflow_versions
            FOR EACH ROW EXECUTE FUNCTION fn_enforce_awfv_immutability();
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_awfv_immutability ON approval_workflow_versions;")
        op.execute("DROP FUNCTION IF EXISTS fn_enforce_awfv_immutability();")
        for tbl in reversed(ERP_E_TABLES):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {tbl};")

    for tbl in reversed(ERP_E_TABLES):
        op.drop_table(tbl)

    for col in [
        "cost_center",
        "department",
        "posted_journal_id",
        "approved_amount_paise",
        "settlement_status",
        "payment_status",
        "posting_status",
        "approval_status",
        "exception_status",
        "tax_review_status",
    ]:
        op.drop_column("invoices", col)
