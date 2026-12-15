"""ERP-D versioned Indian tax & compliance engine, RLS, and rule immutability trigger.

Revision ID: 0004_erp_d
Revises: 0003_erp_c
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_erp_d"
down_revision: str | Sequence[str] | None = "0003_erp_c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ERP_D_TABLES = [
    "regulatory_sources",
    "tax_regimes",
    "tax_categories",
    "tax_rule_versions",
    "tax_rates",
    "hsn_classifications",
    "sac_classifications",
    "org_tax_registrations",
    "tax_calculations",
    "tax_calculation_lines",
    "tax_liabilities",
    "input_tax_credits",
    "tax_certificates",
    "tds_deductions",
    "compliance_periods",
    "tax_reconciliation_records",
]


def upgrade() -> None:
    op.create_table(
        "regulatory_sources",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("source_url", sa.String(), nullable=False),
        sa.Column("legislation_ref", sa.String(), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("transaction_category", sa.String(), nullable=False),
        sa.Column("last_verified_date", sa.Date(), nullable=False),
        sa.Column(
            "professional_review_status",
            sa.String(),
            nullable=False,
            server_default="pending_ca_review",
        ),
        sa.Column("notes", sa.String(), nullable=False, server_default=""),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_reg_src_org_id"),
        sa.UniqueConstraint("org_id", "legislation_ref", name="uq_reg_src_org_ref"),
    )
    op.create_index("ix_reg_src_org_id", "regulatory_sources", ["org_id"])

    op.create_table(
        "tax_regimes",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("tax_domain", sa.String(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("description", sa.String(), nullable=False, server_default=""),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_tax_regime_org_id"),
        sa.UniqueConstraint("org_id", "code", name="uq_tax_regime_org_code"),
    )
    op.create_index("ix_tax_regimes_org_id", "tax_regimes", ["org_id"])

    op.create_table(
        "tax_categories",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("tax_domain", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=False, server_default=""),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_tax_cat_org_id"),
        sa.UniqueConstraint("org_id", "code", name="uq_tax_cat_org_code"),
    )
    op.create_index("ix_tax_categories_org_id", "tax_categories", ["org_id"])

    op.create_table(
        "tax_rule_versions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("regime_id", sa.String(), nullable=False),
        sa.Column("category_id", sa.String(), nullable=False),
        sa.Column("regulatory_source_id", sa.String(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("section_code", sa.String(), nullable=False),
        sa.Column("traces_payment_code", sa.String(), nullable=True),
        sa.Column("return_form", sa.String(), nullable=True),
        sa.Column("description", sa.String(), nullable=False, server_default=""),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(), nullable=False, server_default="draft"),
        sa.Column("is_rcm", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "is_itc_blocked_17_5", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "single_txn_threshold_paise", sa.BigInteger(), nullable=False, server_default="0"
        ),
        sa.Column("annual_threshold_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("higher_rate_no_pan_bps", sa.Integer(), nullable=False, server_default="2000"),
        sa.Column(
            "created_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("reviewed_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("activated_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_tax_rule_org_id"),
        sa.ForeignKeyConstraint(
            ["org_id", "regime_id"],
            ["tax_regimes.org_id", "tax_regimes.id"],
            name="fk_tax_rule_org_regime",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "category_id"],
            ["tax_categories.org_id", "tax_categories.id"],
            name="fk_tax_rule_org_cat",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "regulatory_source_id"],
            ["regulatory_sources.org_id", "regulatory_sources.id"],
            name="fk_tax_rule_org_regsrc",
        ),
    )
    op.create_index("ix_tax_rule_versions_org_id", "tax_rule_versions", ["org_id"])
    op.create_index("ix_tax_rule_versions_status", "tax_rule_versions", ["status"])

    op.create_table(
        "tax_rates",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("rule_version_id", sa.String(), nullable=False),
        sa.Column("component_code", sa.String(), nullable=False),
        sa.Column("rate_bps", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cess_bps", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(
            ["org_id", "rule_version_id"],
            ["tax_rule_versions.org_id", "tax_rule_versions.id"],
            name="fk_tax_rate_org_rule",
        ),
    )
    op.create_index("ix_tax_rates_org_id", "tax_rates", ["org_id"])

    op.create_table(
        "hsn_classifications",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("gst_category", sa.String(), nullable=False, server_default="standard"),
        sa.Column("gst_rate_bps", sa.Integer(), nullable=False, server_default="1800"),
        sa.Column("cess_bps", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "is_rcm_applicable", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "is_itc_blocked_17_5", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.UniqueConstraint("org_id", "code", "effective_from", name="uq_hsn_org_code_eff"),
    )
    op.create_index("ix_hsn_org_id", "hsn_classifications", ["org_id"])

    op.create_table(
        "sac_classifications",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("gst_category", sa.String(), nullable=False, server_default="standard"),
        sa.Column("gst_rate_bps", sa.Integer(), nullable=False, server_default="1800"),
        sa.Column("cess_bps", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "is_rcm_applicable", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "is_itc_blocked_17_5", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.UniqueConstraint("org_id", "code", "effective_from", name="uq_sac_org_code_eff"),
    )
    op.create_index("ix_sac_org_id", "sac_classifications", ["org_id"])

    op.create_table(
        "org_tax_registrations",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("location_name", sa.String(), nullable=False),
        sa.Column("gstin", sa.String(), nullable=False),
        sa.Column("state_code", sa.String(), nullable=False),
        sa.Column(
            "is_union_territory", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("pan_masked", sa.String(), nullable=False, server_default=""),
        sa.Column("tan", sa.String(), nullable=False, server_default=""),
        sa.Column(
            "composition_scheme", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_org_tax_reg_org_id"),
        sa.UniqueConstraint("org_id", "gstin", name="uq_org_tax_reg_gstin"),
    )
    op.create_index("ix_org_tax_reg_org_id", "org_tax_registrations", ["org_id"])

    op.create_table(
        "tax_calculations",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("invoice_id", sa.String(), nullable=False),
        sa.Column("vendor_id", sa.String(), nullable=False),
        sa.Column("tax_domain", sa.String(), nullable=False),
        sa.Column("rule_version_id", sa.String(), nullable=True),
        sa.Column("regime_code", sa.String(), nullable=False, server_default=""),
        sa.Column("statutory_ref", sa.String(), nullable=False, server_default=""),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("trigger_event_date", sa.Date(), nullable=True),
        sa.Column("pricing_mode", sa.String(), nullable=False, server_default="exclusive"),
        sa.Column("place_of_supply_state", sa.String(), nullable=False, server_default=""),
        sa.Column("supplier_state", sa.String(), nullable=False, server_default=""),
        sa.Column("supply_type", sa.String(), nullable=False, server_default="intra_state"),
        sa.Column(
            "is_reverse_charge", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("taxable_base_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("tax_amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cgst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("sgst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("utgst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("igst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cess_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column(
            "vendor_reported_tax_paise", sa.BigInteger(), nullable=False, server_default="0"
        ),
        sa.Column("difference_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("rounding_note", sa.String(), nullable=False, server_default=""),
        sa.Column("explanation", sa.String(), nullable=False, server_default=""),
        sa.Column(
            "validation_findings_json", sa.JSON(), nullable=False, server_default="[]"
        ),
        sa.Column(
            "professional_review_status",
            sa.String(),
            nullable=False,
            server_default="pending_ca_review",
        ),
        sa.Column("status", sa.String(), nullable=False, server_default="computed"),
        sa.Column(
            "created_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_tax_calc_org_id"),
        sa.ForeignKeyConstraint(
            ["org_id", "invoice_id"],
            ["invoices.org_id", "invoices.id"],
            name="fk_tax_calc_org_invoice",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_tax_calc_org_vendor",
        ),
    )
    op.create_index("ix_tax_calculations_org_id", "tax_calculations", ["org_id"])
    op.create_index("ix_tax_calculations_invoice_id", "tax_calculations", ["invoice_id"])

    op.create_table(
        "tax_calculation_lines",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("tax_calculation_id", sa.String(), nullable=False),
        sa.Column("line_ref", sa.String(), nullable=False),
        sa.Column("hsn_sac_code", sa.String(), nullable=False, server_default=""),
        sa.Column("tax_category", sa.String(), nullable=False, server_default="standard"),
        sa.Column("taxable_base_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("applied_rate_bps", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tax_amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cgst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("sgst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("utgst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("igst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cess_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(
            ["org_id", "tax_calculation_id"],
            ["tax_calculations.org_id", "tax_calculations.id"],
            name="fk_tax_calc_line_org_calc",
        ),
    )
    op.create_index("ix_tax_calc_lines_org_id", "tax_calculation_lines", ["org_id"])

    op.create_table(
        "tax_liabilities",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("tax_calculation_id", sa.String(), nullable=False),
        sa.Column("invoice_id", sa.String(), nullable=False),
        sa.Column("liability_type", sa.String(), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(), nullable=False, server_default="accrued"),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "idempotency_key", name="uq_tax_liab_org_idem"),
        sa.ForeignKeyConstraint(
            ["org_id", "tax_calculation_id"],
            ["tax_calculations.org_id", "tax_calculations.id"],
            name="fk_tax_liab_org_calc",
        ),
    )
    op.create_index("ix_tax_liabilities_org_id", "tax_liabilities", ["org_id"])

    op.create_table(
        "input_tax_credits",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("tax_calculation_id", sa.String(), nullable=False),
        sa.Column("invoice_id", sa.String(), nullable=False),
        sa.Column(
            "eligibility_status",
            sa.String(),
            nullable=False,
            server_default="potentially_eligible",
        ),
        sa.Column("gstr2b_status", sa.String(), nullable=False, server_default="unmatched"),
        sa.Column("eligible_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("ineligible_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("reversed_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("reclaimed_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("reason", sa.String(), nullable=False, server_default=""),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "invoice_id", name="uq_itc_org_invoice"),
        sa.ForeignKeyConstraint(
            ["org_id", "tax_calculation_id"],
            ["tax_calculations.org_id", "tax_calculations.id"],
            name="fk_itc_org_calc",
        ),
    )
    op.create_index("ix_input_tax_credits_org_id", "input_tax_credits", ["org_id"])

    op.create_table(
        "tax_certificates",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("vendor_id", sa.String(), nullable=False),
        sa.Column("certificate_number", sa.String(), nullable=False),
        sa.Column("section_code", sa.String(), nullable=False),
        sa.Column("reduced_rate_bps", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=False),
        sa.Column("limit_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("utilized_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(), nullable=False, server_default="active"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "certificate_number", name="uq_tax_cert_org_num"),
        sa.ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_tax_cert_org_vendor",
        ),
    )
    op.create_index("ix_tax_certificates_org_id", "tax_certificates", ["org_id"])

    op.create_table(
        "tds_deductions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("tax_calculation_id", sa.String(), nullable=False),
        sa.Column("vendor_id", sa.String(), nullable=False),
        sa.Column("invoice_id", sa.String(), nullable=False),
        sa.Column("rule_version_id", sa.String(), nullable=False),
        sa.Column("fiscal_year", sa.String(), nullable=False),
        sa.Column("credit_date", sa.Date(), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=True),
        sa.Column("trigger_event_date", sa.Date(), nullable=False),
        sa.Column("regime_code", sa.String(), nullable=False),
        sa.Column("section_code", sa.String(), nullable=False),
        sa.Column("traces_payment_code", sa.String(), nullable=True),
        sa.Column("return_form", sa.String(), nullable=False, server_default="26Q"),
        sa.Column("deductee_type", sa.String(), nullable=False, server_default="company_firm"),
        sa.Column("pan_available", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("lower_deduction_cert_id", sa.String(), nullable=True),
        sa.Column("gross_amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cumulative_fy_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("tds_rate_bps", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tds_amount_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(), nullable=False, server_default="computed"),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "idempotency_key", name="uq_tds_ded_org_idem"),
        sa.ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_tds_org_vendor",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "invoice_id"],
            ["invoices.org_id", "invoices.id"],
            name="fk_tds_org_invoice",
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "rule_version_id"],
            ["tax_rule_versions.org_id", "tax_rule_versions.id"],
            name="fk_tds_org_rule",
        ),
    )
    op.create_index("ix_tds_deductions_org_id", "tds_deductions", ["org_id"])
    op.create_index("ix_tds_deductions_trigger_date", "tds_deductions", ["trigger_event_date"])

    op.create_table(
        "compliance_periods",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("period_code", sa.String(), nullable=False),
        sa.Column("tax_domain", sa.String(), nullable=False),
        sa.Column("fiscal_year", sa.String(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="open"),
        sa.UniqueConstraint("org_id", "id", name="uq_comp_per_org_id"),
        sa.UniqueConstraint("org_id", "tax_domain", "period_code", name="uq_comp_per_org_dom_code"),
    )
    op.create_index("ix_compliance_periods_org_id", "compliance_periods", ["org_id"])

    op.create_table(
        "tax_reconciliation_records",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("compliance_period_id", sa.String(), nullable=True),
        sa.Column("source_type", sa.String(), nullable=False, server_default="gstr2b_csv"),
        sa.Column("supplier_gstin", sa.String(), nullable=False, server_default=""),
        sa.Column("invoice_number", sa.String(), nullable=False, server_default=""),
        sa.Column("invoice_date", sa.Date(), nullable=True),
        sa.Column("taxable_value_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("igst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cgst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("sgst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cess_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("matched_invoice_id", sa.String(), nullable=True),
        sa.Column("match_status", sa.String(), nullable=False, server_default="missing_in_books"),
        sa.Column("discrepancy_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("raw_payload_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column(
            "imported_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "compliance_period_id"],
            ["compliance_periods.org_id", "compliance_periods.id"],
            name="fk_tax_recon_org_per",
        ),
    )
    op.create_index("ix_tax_recon_org_id", "tax_reconciliation_records", ["org_id"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in ERP_D_TABLES:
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

        # Activated tax rule versions are immutable except active -> superseded
        op.execute(
            """
            CREATE OR REPLACE FUNCTION fn_enforce_tax_rule_immutability()
            RETURNS TRIGGER AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    IF OLD.status IN ('active', 'superseded') THEN
                        RAISE EXCEPTION 'Activated or superseded tax rule % cannot be deleted',
                            OLD.id;
                    END IF;
                    RETURN OLD;
                END IF;
                IF OLD.status = 'superseded' THEN
                    RAISE EXCEPTION 'Superseded tax rule % is immutable', OLD.id;
                END IF;
                IF OLD.status = 'active' THEN
                    IF NEW.status = 'superseded'
                       AND NEW.section_code = OLD.section_code
                       AND NEW.effective_from = OLD.effective_from
                       AND NEW.single_txn_threshold_paise = OLD.single_txn_threshold_paise
                       AND NEW.annual_threshold_paise = OLD.annual_threshold_paise THEN
                        RETURN NEW;
                    END IF;
                    RAISE EXCEPTION 'Active tax rule % is immutable; create a new version instead',
                        OLD.id;
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;

            CREATE TRIGGER trg_tax_rule_immutability
            BEFORE UPDATE OR DELETE ON tax_rule_versions
            FOR EACH ROW EXECUTE FUNCTION fn_enforce_tax_rule_immutability();
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_tax_rule_immutability ON tax_rule_versions;")
        op.execute("DROP FUNCTION IF EXISTS fn_enforce_tax_rule_immutability();")
        for tbl in reversed(ERP_D_TABLES):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {tbl};")

    for tbl in reversed(ERP_D_TABLES):
        op.drop_table(tbl)
