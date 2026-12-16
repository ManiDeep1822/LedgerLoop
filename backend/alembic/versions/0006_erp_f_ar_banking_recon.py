"""ERP-F accounts receivable subledger, banking, and bank reconciliation.

Revision ID: 0006_erp_f
Revises: 0005_erp_e
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006_erp_f"
down_revision: str | Sequence[str] | None = "0005_erp_e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ERP_F_TABLES = [
    "customers",
    "ar_invoices",
    "ar_invoice_lines",
    "receivables",
    "customer_receipts",
    "receipt_allocations",
    "customer_credits",
    "ar_credit_notes",
    "bank_accounts",
    "bank_statements",
    "bank_statement_lines",
    "reconciliation_matches",
    "reconciliation_allocations",
    "reconciliation_decisions",
]


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("customer_code", sa.String(), nullable=False),
        sa.Column("legal_name", sa.String(), nullable=False),
        sa.Column("trading_name", sa.String(), nullable=False),
        sa.Column("gstin", sa.String(), nullable=True),
        sa.Column("pan_encrypted", sa.String(), nullable=True),
        sa.Column("pan_masked", sa.String(), nullable=True),
        sa.Column("contact_name", sa.String(), nullable=False),
        sa.Column("contact_email", sa.String(), nullable=False),
        sa.Column("contact_phone", sa.String(), nullable=False),
        sa.Column("billing_address", sa.String(), nullable=False),
        sa.Column("shipping_address", sa.String(), nullable=False),
        sa.Column("payment_terms_days", sa.Integer(), nullable=False),
        sa.Column("credit_limit_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "id", name="uq_customers_org_id"),
        sa.UniqueConstraint("org_id", "customer_code", name="uq_customers_org_code"),
    )
    op.create_index("ix_customers_org_id", "customers", ["org_id"])
    op.create_index("ix_customers_status", "customers", ["status"])

    op.create_table(
        "ar_invoices",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("customer_id", sa.String(), nullable=False),
        sa.Column("invoice_number", sa.String(), nullable=False),
        sa.Column("note_type", sa.String(), nullable=False),
        sa.Column("parent_ar_invoice_id", sa.String(), nullable=True),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False),
        sa.Column("subtotal_paise", sa.BigInteger(), nullable=False),
        sa.Column("discount_paise", sa.BigInteger(), nullable=False),
        sa.Column("tax_paise", sa.BigInteger(), nullable=False),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column("hsn_sac_code", sa.String(), nullable=False),
        sa.Column("place_of_supply_state", sa.String(), nullable=False),
        sa.Column("tax_regime_code", sa.String(), nullable=False),
        sa.Column("tax_statutory_ref", sa.String(), nullable=False),
        sa.Column("tax_status", sa.String(), nullable=False),
        sa.Column("approval_status", sa.String(), nullable=False),
        sa.Column("revenue_status", sa.String(), nullable=False),
        sa.Column("journal_id", sa.String(), nullable=True),
        sa.Column("approved_by_user_id", sa.String(), nullable=True),
        sa.Column("recognized_by_user_id", sa.String(), nullable=True),
        sa.Column("recognized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["recognized_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "customer_id"],
            ["customers.org_id", "customers.id"],
            name="fk_ar_inv_org_cust",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "id", name="uq_ar_inv_org_id"),
        sa.UniqueConstraint("org_id", "invoice_number", name="uq_ar_inv_org_num"),
    )
    op.create_index("ix_ar_invoices_org_id", "ar_invoices", ["org_id"])
    op.create_index("ix_ar_invoices_customer_id", "ar_invoices", ["customer_id"])

    op.create_table(
        "ar_invoice_lines",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("ar_invoice_id", sa.String(), nullable=False),
        sa.Column("line_ref", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("hsn_sac_code", sa.String(), nullable=False),
        sa.Column("qty", sa.Numeric(14, 4), nullable=False),
        sa.Column("unit_price_paise", sa.BigInteger(), nullable=False),
        sa.Column("discount_paise", sa.BigInteger(), nullable=False),
        sa.Column("tax_bps", sa.Integer(), nullable=False),
        sa.Column("tax_paise", sa.BigInteger(), nullable=False),
        sa.Column("line_total_paise", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "ar_invoice_id"],
            ["ar_invoices.org_id", "ar_invoices.id"],
            name="fk_ar_line_org_inv",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ar_invoice_lines_org_id", "ar_invoice_lines", ["org_id"])
    op.create_index("ix_ar_invoice_lines_inv", "ar_invoice_lines", ["ar_invoice_id"])

    op.create_table(
        "receivables",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("customer_id", sa.String(), nullable=False),
        sa.Column("ar_invoice_id", sa.String(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False),
        sa.Column("original_paise", sa.BigInteger(), nullable=False),
        sa.Column("posted_paise", sa.BigInteger(), nullable=False),
        sa.Column("tax_paise", sa.BigInteger(), nullable=False),
        sa.Column("credit_adj_paise", sa.BigInteger(), nullable=False),
        sa.Column("debit_adj_paise", sa.BigInteger(), nullable=False),
        sa.Column("allocated_receipt_paise", sa.BigInteger(), nullable=False),
        sa.Column("writeoff_paise", sa.BigInteger(), nullable=False),
        sa.Column("outstanding_paise", sa.BigInteger(), nullable=False),
        sa.Column("disputed_paise", sa.BigInteger(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("journal_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "customer_id"],
            ["customers.org_id", "customers.id"],
            name="fk_recv_org_cust",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "ar_invoice_id"],
            ["ar_invoices.org_id", "ar_invoices.id"],
            name="fk_recv_org_inv",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "id", name="uq_recv_org_id"),
        sa.UniqueConstraint("org_id", "ar_invoice_id", name="uq_recv_org_inv"),
    )
    op.create_index("ix_receivables_org_id", "receivables", ["org_id"])
    op.create_index("ix_receivables_customer_id", "receivables", ["customer_id"])

    op.create_table(
        "customer_receipts",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("customer_id", sa.String(), nullable=False),
        sa.Column("receipt_number", sa.String(), nullable=False),
        sa.Column("receipt_date", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("allocated_paise", sa.BigInteger(), nullable=False),
        sa.Column("unallocated_paise", sa.BigInteger(), nullable=False),
        sa.Column("payment_method", sa.String(), nullable=False),
        sa.Column("reference", sa.String(), nullable=False),
        sa.Column("utr_reference", sa.String(), nullable=False),
        sa.Column("bank_account_id", sa.String(), nullable=True),
        sa.Column("is_advance", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("journal_id", sa.String(), nullable=True),
        sa.Column("reversal_journal_id", sa.String(), nullable=True),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column("created_by_user_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "customer_id"],
            ["customers.org_id", "customers.id"],
            name="fk_rcpt_org_cust",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "id", name="uq_rcpt_org_id"),
        sa.UniqueConstraint("org_id", "idempotency_key", name="uq_rcpt_org_idem"),
    )
    op.create_index("ix_customer_receipts_org_id", "customer_receipts", ["org_id"])
    op.create_index("ix_customer_receipts_utr", "customer_receipts", ["utr_reference"])

    op.create_table(
        "receipt_allocations",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("receipt_id", sa.String(), nullable=False),
        sa.Column("receivable_id", sa.String(), nullable=False),
        sa.Column("allocated_paise", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_by_user_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "receipt_id"],
            ["customer_receipts.org_id", "customer_receipts.id"],
            name="fk_ralloc_org_rcpt",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "receivable_id"],
            ["receivables.org_id", "receivables.id"],
            name="fk_ralloc_org_recv",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_receipt_allocations_org_id", "receipt_allocations", ["org_id"])
    op.create_index("ix_receipt_allocations_rcpt", "receipt_allocations", ["receipt_id"])

    op.create_table(
        "customer_credits",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("customer_id", sa.String(), nullable=False),
        sa.Column("source_type", sa.String(), nullable=False),
        sa.Column("source_id", sa.String(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False),
        sa.Column("original_paise", sa.BigInteger(), nullable=False),
        sa.Column("remaining_paise", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "customer_id"],
            ["customers.org_id", "customers.id"],
            name="fk_ccred_org_cust",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_customer_credits_org_id", "customer_credits", ["org_id"])

    op.create_table(
        "ar_credit_notes",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("customer_id", sa.String(), nullable=False),
        sa.Column("ar_invoice_id", sa.String(), nullable=False),
        sa.Column("receivable_id", sa.String(), nullable=False),
        sa.Column("note_number", sa.String(), nullable=False),
        sa.Column("note_type", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("tax_paise", sa.BigInteger(), nullable=False),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("journal_id", sa.String(), nullable=True),
        sa.Column("approved_by_user_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "customer_id"],
            ["customers.org_id", "customers.id"],
            name="fk_arcn_org_cust",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "receivable_id"],
            ["receivables.org_id", "receivables.id"],
            name="fk_arcn_org_recv",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ar_credit_notes_org_id", "ar_credit_notes", ["org_id"])

    op.create_table(
        "bank_accounts",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("account_code", sa.String(), nullable=False),
        sa.Column("bank_name", sa.String(), nullable=False),
        sa.Column("account_number_masked", sa.String(), nullable=False),
        sa.Column("account_number_encrypted", sa.String(), nullable=False),
        sa.Column("ifsc_code", sa.String(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False),
        sa.Column("gl_account_id", sa.String(), nullable=False),
        sa.Column("opening_balance_paise", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("pending_change_json", sa.JSON(), nullable=True),
        sa.Column("maker_user_id", sa.String(), nullable=False),
        sa.Column("checker_user_id", sa.String(), nullable=True),
        sa.Column("change_approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["maker_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["checker_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "gl_account_id"],
            ["accounts.org_id", "accounts.id"],
            name="fk_bank_acct_org_gl",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "id", name="uq_bank_acct_org_id"),
        sa.UniqueConstraint("org_id", "account_code", name="uq_bank_acct_org_code"),
    )
    op.create_index("ix_bank_accounts_org_id", "bank_accounts", ["org_id"])

    op.create_table(
        "bank_statements",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("bank_account_id", sa.String(), nullable=False),
        sa.Column("document_id", sa.String(), nullable=True),
        sa.Column("adapter_code", sa.String(), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("opening_balance_paise", sa.BigInteger(), nullable=False),
        sa.Column("closing_balance_paise", sa.BigInteger(), nullable=False),
        sa.Column("line_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("validation_notes", sa.String(), nullable=False),
        sa.Column("imported_by_user_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["imported_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "bank_account_id"],
            ["bank_accounts.org_id", "bank_accounts.id"],
            name="fk_bstmt_org_acct",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "id", name="uq_bstmt_org_id"),
        sa.UniqueConstraint("org_id", "bank_account_id", "sha256", name="uq_bstmt_org_acct_sha"),
    )
    op.create_index("ix_bank_statements_org_id", "bank_statements", ["org_id"])

    op.create_table(
        "bank_statement_lines",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("statement_id", sa.String(), nullable=False),
        sa.Column("bank_account_id", sa.String(), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("txn_date", sa.Date(), nullable=False),
        sa.Column("value_date", sa.Date(), nullable=False),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("debit_paise", sa.BigInteger(), nullable=False),
        sa.Column("credit_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False),
        sa.Column("reference", sa.String(), nullable=False),
        sa.Column("utr", sa.String(), nullable=False),
        sa.Column("running_balance_paise", sa.BigInteger(), nullable=True),
        sa.Column("recon_status", sa.String(), nullable=False),
        sa.Column("matched_paise", sa.BigInteger(), nullable=False),
        sa.Column("duplicate_candidate_of_id", sa.String(), nullable=True),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "statement_id"],
            ["bank_statements.org_id", "bank_statements.id"],
            name="fk_bsline_org_stmt",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "bank_account_id"],
            ["bank_accounts.org_id", "bank_accounts.id"],
            name="fk_bsline_org_acct",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "id", name="uq_bsline_org_id"),
    )
    op.create_index("ix_bank_statement_lines_org_id", "bank_statement_lines", ["org_id"])
    op.create_index("ix_bank_statement_lines_stmt", "bank_statement_lines", ["statement_id"])
    op.create_index("ix_bank_statement_lines_utr", "bank_statement_lines", ["utr"])

    op.create_table(
        "reconciliation_matches",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("bank_account_id", sa.String(), nullable=False),
        sa.Column("match_type", sa.String(), nullable=False),
        sa.Column("match_category", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("confidence_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("total_statement_paise", sa.BigInteger(), nullable=False),
        sa.Column("total_ledger_paise", sa.BigInteger(), nullable=False),
        sa.Column("variance_paise", sa.BigInteger(), nullable=False),
        sa.Column("explanation", sa.String(), nullable=False),
        sa.Column("hindsight_memory_id", sa.String(), nullable=True),
        sa.Column("journal_id", sa.String(), nullable=True),
        sa.Column("reversal_journal_id", sa.String(), nullable=True),
        sa.Column("confirmed_by_user_id", sa.String(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unmatched_by_user_id", sa.String(), nullable=True),
        sa.Column("unmatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["confirmed_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["unmatched_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "bank_account_id"],
            ["bank_accounts.org_id", "bank_accounts.id"],
            name="fk_rmatch_org_acct",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "id", name="uq_rmatch_org_id"),
        sa.UniqueConstraint("org_id", "idempotency_key", name="uq_rmatch_org_idem"),
    )
    op.create_index("ix_reconciliation_matches_org_id", "reconciliation_matches", ["org_id"])

    op.create_table(
        "reconciliation_allocations",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("match_id", sa.String(), nullable=False),
        sa.Column("statement_line_id", sa.String(), nullable=False),
        sa.Column("target_type", sa.String(), nullable=False),
        sa.Column("target_id", sa.String(), nullable=False),
        sa.Column("allocated_paise", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "match_id"],
            ["reconciliation_matches.org_id", "reconciliation_matches.id"],
            name="fk_ralloc2_org_match",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "statement_line_id"],
            ["bank_statement_lines.org_id", "bank_statement_lines.id"],
            name="fk_ralloc2_org_line",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_reconciliation_allocations_org_id", "reconciliation_allocations", ["org_id"]
    )
    op.create_index(
        "ix_reconciliation_allocations_match", "reconciliation_allocations", ["match_id"]
    )

    op.create_table(
        "reconciliation_decisions",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("match_id", sa.String(), nullable=False),
        sa.Column("statement_line_id", sa.String(), nullable=True),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("hindsight_retained", sa.Boolean(), nullable=False),
        sa.Column("actor_user_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["org_id", "match_id"],
            ["reconciliation_matches.org_id", "reconciliation_matches.id"],
            name="fk_rdec_org_match",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_reconciliation_decisions_org_id", "reconciliation_decisions", ["org_id"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in ERP_F_TABLES:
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
        for tbl in reversed(ERP_F_TABLES):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {tbl};")

    for tbl in reversed(ERP_F_TABLES):
        op.drop_table(tbl)
