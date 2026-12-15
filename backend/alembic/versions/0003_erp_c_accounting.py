"""ERP-C deterministic double-entry accounting engine, RLS, and PostgreSQL triggers.

Revision ID: 0003_erp_c
Revises: 0002_erp_b
Create Date: 2026-12-16
"""

import sqlalchemy as sa

from alembic import op

revision = "0003_erp_c"
down_revision = "0002_erp_b"
branch_labels = None
depends_on = None

ERP_C_TABLES = [
    "accounts",
    "fiscal_years",
    "accounting_periods",
    "journals",
    "journal_lines",
    "posting_idempotency_records",
]


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("account_type", sa.String(), nullable=False),
        sa.Column("parent_account_id", sa.String(), nullable=True),
        sa.Column("is_control_account", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_postable", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("normal_balance", sa.String(), nullable=False, server_default="debit"),
        sa.Column("currency_restriction", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False, server_default="active"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_accounts_org_id"),
        sa.UniqueConstraint("org_id", "code", name="uq_accounts_org_code"),
        sa.ForeignKeyConstraint(
            ["org_id", "parent_account_id"],
            ["accounts.org_id", "accounts.id"],
            name="fk_accounts_org_parent",
        ),
    )
    op.create_index("ix_accounts_org_id", "accounts", ["org_id"])
    op.create_index("ix_accounts_code", "accounts", ["code"])
    op.create_index("ix_accounts_type", "accounts", ["account_type"])

    op.create_table(
        "fiscal_years",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="open"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_fy_org_id"),
        sa.UniqueConstraint("org_id", "name", name="uq_fy_org_name"),
    )
    op.create_index("ix_fy_org_id", "fiscal_years", ["org_id"])

    op.create_table(
        "accounting_periods",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("fiscal_year_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("period_number", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="open"),
        sa.Column("closed_by_user_id", sa.String(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_period_org_id"),
        sa.UniqueConstraint("org_id", "fiscal_year_id", "period_number", name="uq_period_fy_num"),
        sa.ForeignKeyConstraint(
            ["org_id", "fiscal_year_id"],
            ["fiscal_years.org_id", "fiscal_years.id"],
            name="fk_period_org_fy",
        ),
    )
    op.create_index("ix_period_org_id", "accounting_periods", ["org_id"])
    op.create_index("ix_period_dates", "accounting_periods", ["org_id", "start_date", "end_date"])

    op.create_table(
        "journals",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("journal_number", sa.String(), nullable=False),
        sa.Column("journal_type", sa.String(), nullable=False, server_default="manual"),
        sa.Column("transaction_date", sa.Date(), nullable=False),
        sa.Column("period_id", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("source_type", sa.String(), nullable=True),
        sa.Column("source_id", sa.String(), nullable=True),
        sa.Column("idempotency_key", sa.String(), nullable=True),
        sa.Column("currency", sa.String(), nullable=False, server_default="INR"),
        sa.Column("exchange_rate", sa.Numeric(18, 6), nullable=False, server_default="1.000000"),
        sa.Column("status", sa.String(), nullable=False, server_default="draft"),
        sa.Column("created_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("posted_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_journal_id", sa.String(), nullable=True),
        sa.Column("reversed_by_journal_id", sa.String(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_journals_org_id"),
        sa.UniqueConstraint("org_id", "journal_number", name="uq_journals_org_number"),
        sa.ForeignKeyConstraint(
            ["org_id", "period_id"],
            ["accounting_periods.org_id", "accounting_periods.id"],
            name="fk_journals_org_period",
        ),
    )
    op.create_index("ix_journals_org_id", "journals", ["org_id"])
    op.create_index("ix_journals_status", "journals", ["status"])
    op.create_index("ix_journals_tx_date", "journals", ["transaction_date"])

    op.create_table(
        "journal_lines",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("journal_id", sa.String(), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.String(), nullable=False),
        sa.Column("debit_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("credit_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("transaction_currency", sa.String(), nullable=False, server_default="INR"),
        sa.Column("functional_debit_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("functional_credit_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("description", sa.String(), nullable=False, server_default=""),
        sa.Column("vendor_id", sa.String(), nullable=True),
        sa.Column("customer_ref", sa.String(), nullable=True),
        sa.Column("cost_center", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(
            ["org_id", "journal_id"],
            ["journals.org_id", "journals.id"],
            name="fk_jline_org_journal",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "account_id"],
            ["accounts.org_id", "accounts.id"],
            name="fk_jline_org_account",
        ),
        sa.CheckConstraint("debit_paise >= 0 AND credit_paise >= 0", name="ck_jline_nonneg"),
        sa.CheckConstraint(
            "(debit_paise > 0 AND credit_paise = 0) OR (credit_paise > 0 AND debit_paise = 0)",
            name="ck_jline_dc_exclusive",
        ),
        sa.CheckConstraint(
            "(functional_debit_paise > 0 AND functional_credit_paise = 0) "
            "OR (functional_credit_paise > 0 AND functional_debit_paise = 0)",
            name="ck_jline_func_dc_exclusive",
        ),
    )
    op.create_index("ix_jline_org_id", "journal_lines", ["org_id"])
    op.create_index("ix_jline_journal_id", "journal_lines", ["journal_id"])
    op.create_index("ix_jline_account_id", "journal_lines", ["account_id"])

    op.create_table(
        "posting_idempotency_records",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column("source_type", sa.String(), nullable=False),
        sa.Column("source_id", sa.String(), nullable=False),
        sa.Column("journal_id", sa.String(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "idempotency_key", name="uq_post_idem_org_key"),
        sa.ForeignKeyConstraint(
            ["org_id", "journal_id"],
            ["journals.org_id", "journals.id"],
            name="fk_post_idem_org_journal",
        ),
    )
    op.create_index("ix_post_idem_org_id", "posting_idempotency_records", ["org_id"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in ERP_C_TABLES:
            op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;")
            op.execute(
                f"""
                CREATE POLICY tenant_isolation_policy ON {tbl}
                USING (
                    NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                    AND org_id = NULLIF(current_setting('app.current_org_id', true), '')
                )
                WITH CHECK (
                    NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                    AND org_id = NULLIF(current_setting('app.current_org_id', true), '')
                );
                """
            )
            op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tbl} TO ledgerloop_app;")

        # PostgreSQL deferred constraint trigger for balanced posted journals + open period
        op.execute(
            """
            CREATE OR REPLACE FUNCTION fn_enforce_posted_journal_invariants()
            RETURNS TRIGGER AS $$
            DECLARE
                v_journal RECORD;
                v_period_status TEXT;
                v_debit_sum BIGINT;
                v_credit_sum BIGINT;
                v_invalid_accts INTEGER;
            BEGIN
                SELECT * INTO v_journal FROM journals
                WHERE id = NEW.id;

                IF v_journal IS NULL OR v_journal.status <> 'posted' THEN
                    RETURN NEW;
                END IF;

                SELECT status INTO v_period_status FROM accounting_periods
                WHERE id = v_journal.period_id AND org_id = v_journal.org_id;
                IF v_period_status IS DISTINCT FROM 'open' THEN
                    RAISE EXCEPTION 'Cannot post journal % into non-open period (status=%)',
                        v_journal.id, v_period_status;
                END IF;

                SELECT COALESCE(SUM(functional_debit_paise), 0),
                       COALESCE(SUM(functional_credit_paise), 0)
                INTO v_debit_sum, v_credit_sum
                FROM journal_lines
                WHERE journal_id = v_journal.id AND org_id = v_journal.org_id;

                IF v_debit_sum <= 0 OR v_debit_sum <> v_credit_sum THEN
                    RAISE EXCEPTION 'Posted journal % is unbalanced or zero (debit=%, credit=%)',
                        v_journal.id, v_debit_sum, v_credit_sum;
                END IF;

                SELECT COUNT(*) INTO v_invalid_accts
                FROM journal_lines jl
                JOIN accounts a ON a.id = jl.account_id AND a.org_id = jl.org_id
                WHERE jl.journal_id = v_journal.id
                  AND (a.status <> 'active' OR a.is_postable = FALSE);

                IF v_invalid_accts > 0 THEN
                    RAISE EXCEPTION 'Posted journal % references archived or non-postable accounts',
                        v_journal.id;
                END IF;

                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;

            CREATE CONSTRAINT TRIGGER trg_journals_posted_invariants
            AFTER INSERT OR UPDATE ON journals
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION fn_enforce_posted_journal_invariants();

            CREATE OR REPLACE FUNCTION fn_enforce_journal_immutability()
            RETURNS TRIGGER AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    IF OLD.status IN ('posted', 'reversed') THEN
                        RAISE EXCEPTION 'Posted or reversed journal % cannot be deleted', OLD.id;
                    END IF;
                    RETURN OLD;
                END IF;
                IF OLD.status = 'reversed' THEN
                    RAISE EXCEPTION 'Reversed journal % is immutable', OLD.id;
                END IF;
                IF OLD.status = 'posted' THEN
                    IF NEW.status = 'reversed'
                       AND NEW.reversed_by_journal_id IS NOT NULL
                       AND NEW.period_id = OLD.period_id
                       AND NEW.transaction_date = OLD.transaction_date
                       AND NEW.description = OLD.description
                       AND NEW.currency = OLD.currency
                       AND NEW.exchange_rate = OLD.exchange_rate THEN
                        RETURN NEW;
                    END IF;
                    RAISE EXCEPTION 'Posted journal % is immutable; create a reversal instead',
                        OLD.id;
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;

            CREATE TRIGGER trg_journals_immutability
            BEFORE UPDATE OR DELETE ON journals
            FOR EACH ROW EXECUTE FUNCTION fn_enforce_journal_immutability();

            CREATE OR REPLACE FUNCTION fn_enforce_jline_immutability()
            RETURNS TRIGGER AS $$
            DECLARE
                v_status TEXT;
            BEGIN
                SELECT status INTO v_status FROM journals
                WHERE id = COALESCE(OLD.journal_id, NEW.journal_id);
                IF v_status IN ('posted', 'reversed') THEN
                    RAISE EXCEPTION
                        'Lines of posted/reversed journal cannot be modified or deleted';
                END IF;
                RETURN COALESCE(NEW, OLD);
            END;
            $$ LANGUAGE plpgsql;

            CREATE TRIGGER trg_jlines_immutability
            BEFORE INSERT OR UPDATE OR DELETE ON journal_lines
            FOR EACH ROW EXECUTE FUNCTION fn_enforce_jline_immutability();
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_jlines_immutability ON journal_lines;")
        op.execute("DROP FUNCTION IF EXISTS fn_enforce_jline_immutability();")
        op.execute("DROP TRIGGER IF EXISTS trg_journals_immutability ON journals;")
        op.execute("DROP FUNCTION IF EXISTS fn_enforce_journal_immutability();")
        op.execute("DROP TRIGGER IF EXISTS trg_journals_posted_invariants ON journals;")
        op.execute("DROP FUNCTION IF EXISTS fn_enforce_posted_journal_invariants();")
        for tbl in reversed(ERP_C_TABLES):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {tbl};")
    for tbl in reversed(ERP_C_TABLES):
        op.drop_table(tbl)
