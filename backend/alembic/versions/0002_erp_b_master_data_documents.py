"""ERP-B master data, procurement, invoice ingestion, and document pipeline.

Revision ID: 0002_erp_b
Revises: 0001_erp_a
Create Date: 2026-12-16
"""

import sqlalchemy as sa

from alembic import op

revision = "0002_erp_b"
down_revision = "0001_erp_a"
branch_labels = None
depends_on = None

NEW_TENANT_TABLES = [
    "vendor_bank_change_requests",
    "documents",
    "document_versions",
    "document_jobs",
]


def upgrade() -> None:
    # 1. Extend vendors
    op.add_column("vendors", sa.Column("vendor_code", sa.String(), nullable=True))
    op.add_column(
        "vendors", sa.Column("legal_name", sa.String(), nullable=False, server_default="")
    )
    op.add_column(
        "vendors", sa.Column("trading_name", sa.String(), nullable=False, server_default="")
    )
    op.add_column("vendors", sa.Column("gstin", sa.String(), nullable=False, server_default=""))
    op.add_column("vendors", sa.Column("pan_encrypted", sa.String(), nullable=True))
    op.add_column(
        "vendors", sa.Column("pan_masked", sa.String(), nullable=False, server_default="")
    )
    op.add_column(
        "vendors", sa.Column("registered_address", sa.String(), nullable=False, server_default="")
    )
    op.add_column(
        "vendors", sa.Column("billing_address", sa.String(), nullable=False, server_default="")
    )
    op.add_column(
        "vendors", sa.Column("contact_name", sa.String(), nullable=False, server_default="")
    )
    op.add_column(
        "vendors", sa.Column("contact_email", sa.String(), nullable=False, server_default="")
    )
    op.add_column(
        "vendors", sa.Column("contact_phone", sa.String(), nullable=False, server_default="")
    )
    op.add_column(
        "vendors", sa.Column("currency", sa.String(), nullable=False, server_default="INR")
    )
    op.add_column(
        "vendors", sa.Column("msme_category", sa.String(), nullable=False, server_default="none")
    )
    op.add_column(
        "vendors",
        sa.Column("msme_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("vendors", sa.Column("bank_account_encrypted", sa.String(), nullable=True))
    op.add_column(
        "vendors", sa.Column("bank_account_masked", sa.String(), nullable=False, server_default="")
    )
    op.add_column("vendors", sa.Column("bank_ifsc", sa.String(), nullable=False, server_default=""))
    op.add_column(
        "vendors",
        sa.Column("bank_beneficiary_name", sa.String(), nullable=False, server_default=""),
    )
    op.add_column("vendors", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "vendors",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.add_column(
        "vendors",
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_vendors_vendor_code", "vendors", ["vendor_code"])
    op.create_unique_constraint("uq_vendors_org_code", "vendors", ["org_id", "vendor_code"])

    # 2. Extend purchase_orders & po_items
    op.add_column("purchase_orders", sa.Column("po_number", sa.String(), nullable=True))
    op.add_column(
        "purchase_orders", sa.Column("status", sa.String(), nullable=False, server_default="issued")
    )
    op.add_column(
        "purchase_orders",
        sa.Column("discount_paise", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "purchase_orders", sa.Column("tax_paise", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column(
        "purchase_orders",
        sa.Column("expected_delivery_date", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "purchase_orders", sa.Column("notes", sa.String(), nullable=False, server_default="")
    )
    op.add_column(
        "purchase_orders",
        sa.Column("revision_number", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "purchase_orders", sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("purchase_orders", sa.Column("issued_by_user_id", sa.String(), nullable=True))
    op.add_column("purchase_orders", sa.Column("document_id", sa.String(), nullable=True))
    op.add_column(
        "purchase_orders",
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_purchase_orders_po_number", "purchase_orders", ["po_number"])
    op.create_index("ix_purchase_orders_status", "purchase_orders", ["status"])
    op.create_unique_constraint("uq_po_org_number", "purchase_orders", ["org_id", "po_number"])

    op.add_column("po_items", sa.Column("uom", sa.String(), nullable=False, server_default="EA"))
    op.add_column(
        "po_items", sa.Column("received_qty", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column(
        "po_items", sa.Column("discount_paise", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column(
        "po_items", sa.Column("tax_bps", sa.Integer(), nullable=False, server_default="1800")
    )

    # 3. Extend goods_receipt_notes & grn_items
    op.add_column("goods_receipt_notes", sa.Column("grn_number", sa.String(), nullable=True))
    op.add_column(
        "goods_receipt_notes",
        sa.Column("delivery_ref", sa.String(), nullable=False, server_default=""),
    )
    op.add_column(
        "goods_receipt_notes",
        sa.Column(
            "warehouse_location", sa.String(), nullable=False, server_default="Main Warehouse"
        ),
    )
    op.add_column(
        "goods_receipt_notes",
        sa.Column("verification_status", sa.String(), nullable=False, server_default="verified"),
    )
    op.add_column("goods_receipt_notes", sa.Column("document_id", sa.String(), nullable=True))
    op.add_column(
        "goods_receipt_notes", sa.Column("notes", sa.String(), nullable=False, server_default="")
    )
    op.add_column(
        "goods_receipt_notes",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_goods_receipt_notes_grn_number", "goods_receipt_notes", ["grn_number"])
    op.create_unique_constraint(
        "uq_grn_org_number", "goods_receipt_notes", ["org_id", "grn_number"]
    )

    op.add_column(
        "grn_items", sa.Column("rejected_qty", sa.Integer(), nullable=False, server_default="0")
    )

    # 4. Extend invoices
    op.add_column(
        "invoices", sa.Column("currency", sa.String(), nullable=False, server_default="INR")
    )
    op.add_column(
        "invoices", sa.Column("discount_paise", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column(
        "invoices", sa.Column("source_type", sa.String(), nullable=False, server_default="manual")
    )
    op.add_column("invoices", sa.Column("document_id", sa.String(), nullable=True))
    op.add_column(
        "invoices",
        sa.Column("extraction_status", sa.String(), nullable=False, server_default="verified"),
    )
    op.add_column(
        "invoices",
        sa.Column("verification_status", sa.String(), nullable=False, server_default="verified"),
    )
    op.add_column("invoices", sa.Column("revision_of_invoice_id", sa.String(), nullable=True))
    op.add_column(
        "invoices", sa.Column("note_type", sa.String(), nullable=False, server_default="standard")
    )
    op.add_column(
        "invoices",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_invoices_document_id", "invoices", ["document_id"])

    # 4b. Allow audit_events for master-data/document entities
    op.alter_column("audit_events", "case_id", existing_type=sa.String(), nullable=True)
    op.add_column("audit_events", sa.Column("entity_type", sa.String(), nullable=True))
    op.add_column("audit_events", sa.Column("entity_id", sa.String(), nullable=True))
    op.create_index("ix_audit_events_entity_id", "audit_events", ["entity_id"])

    # 5. Create vendor_bank_change_requests
    op.create_table(
        "vendor_bank_change_requests",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("vendor_id", sa.String(), nullable=False),
        sa.Column("requested_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("new_bank_account_encrypted", sa.String(), nullable=False),
        sa.Column("new_bank_account_masked", sa.String(), nullable=False),
        sa.Column("new_bank_ifsc", sa.String(), nullable=False),
        sa.Column("new_beneficiary_name", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="pending_approval"),
        sa.Column("reviewed_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("review_note", sa.String(), nullable=False, server_default=""),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "vendor_id"], ["vendors.org_id", "vendors.id"], name="fk_vbcr_org_vendor"
        ),
    )
    op.create_index("ix_vbcr_org_id", "vendor_bank_change_requests", ["org_id"])
    op.create_index("ix_vbcr_vendor_id", "vendor_bank_change_requests", ["vendor_id"])
    op.create_index("ix_vbcr_status", "vendor_bank_change_requests", ["status"])

    # 6. Create documents
    op.create_table(
        "documents",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("entity_type", sa.String(), nullable=False, server_default="inbox"),
        sa.Column("entity_id", sa.String(), nullable=True),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("content_type", sa.String(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256_hash", sa.String(), nullable=False),
        sa.Column("storage_bucket", sa.String(), nullable=False),
        sa.Column("storage_key", sa.String(), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("scan_status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("pipeline_status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("extraction_method", sa.String(), nullable=False, server_default="none"),
        sa.Column("extraction_confidence", sa.Float(), nullable=True),
        sa.Column("extracted_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("validation_findings_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("uploaded_by_user_id", sa.String(), nullable=True),
        sa.Column("verified_by_user_id", sa.String(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "id", name="uq_documents_org_id"),
    )
    op.create_index("ix_documents_org_id", "documents", ["org_id"])
    op.create_index("ix_documents_entity_type", "documents", ["entity_type"])
    op.create_index("ix_documents_entity_id", "documents", ["entity_id"])
    op.create_index("ix_documents_sha256_hash", "documents", ["sha256_hash"])
    op.create_index("ix_documents_scan_status", "documents", ["scan_status"])
    op.create_index("ix_documents_pipeline_status", "documents", ["pipeline_status"])

    # 7. Create document_versions
    op.create_table(
        "document_versions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("document_id", sa.String(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("sha256_hash", sa.String(), nullable=False),
        sa.Column("storage_key", sa.String(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("uploaded_by_user_id", sa.String(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "document_id"],
            ["documents.org_id", "documents.id"],
            name="fk_docver_org_doc",
        ),
    )
    op.create_index("ix_docver_org_id", "document_versions", ["org_id"])
    op.create_index("ix_docver_doc_id", "document_versions", ["document_id"])

    # 8. Create document_jobs
    op.create_table(
        "document_jobs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("document_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("lease_owner", sa.String(), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(), nullable=True),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("org_id", "idempotency_key", name="uq_docjob_org_idem"),
        sa.ForeignKeyConstraint(
            ["org_id", "document_id"],
            ["documents.org_id", "documents.id"],
            name="fk_docjob_org_doc",
        ),
    )
    op.create_index("ix_docjob_org_id", "document_jobs", ["org_id"])
    op.create_index("ix_docjob_doc_id", "document_jobs", ["document_id"])
    op.create_index("ix_docjob_status", "document_jobs", ["status"])
    op.create_index("ix_docjob_lease_expires", "document_jobs", ["lease_expires_at"])

    # 9. Enable fail-closed RLS + grants for ledgerloop_app on PostgreSQL
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in NEW_TENANT_TABLES:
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


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in reversed(NEW_TENANT_TABLES):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {tbl};")
    for tbl in reversed(NEW_TENANT_TABLES):
        op.drop_table(tbl)
