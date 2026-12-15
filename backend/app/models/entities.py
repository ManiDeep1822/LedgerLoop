from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Column,
    ForeignKeyConstraint,
    Index,
    Numeric,
    UniqueConstraint,
)
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Global Identity, Multi-Tenancy & Auth Entities (ERP-A)
# ---------------------------------------------------------------------------


class Organization(SQLModel, table=True):
    __tablename__ = "organizations"

    id: str = Field(primary_key=True)
    name: str
    slug: str = Field(unique=True, index=True)
    status: str = Field(default="active")  # active | suspended
    created_at: datetime = Field(default_factory=utc_now)


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: str = Field(primary_key=True)
    email: str = Field(unique=True, index=True)
    full_name: str
    password_hash: str
    email_verified_at: datetime | None = Field(default=None)
    mfa_enabled: bool = Field(default=False)
    mfa_secret_enc: str | None = Field(default=None)
    mfa_recovery_codes_json: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)


class OrganizationMembership(SQLModel, table=True):
    __tablename__ = "organization_memberships"
    __table_args__ = (UniqueConstraint("org_id", "user_id", name="uq_org_user_membership"),)

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    role: str = Field(default="AP_ANALYST")
    approval_limit_paise: int = Field(default=5000000)
    status: str = Field(default="active", index=True)  # active | revoked
    created_at: datetime = Field(default_factory=utc_now)


class SessionFamily(SQLModel, table=True):
    __tablename__ = "session_families"

    id: str = Field(primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    revoked_at: datetime | None = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=utc_now)


class RefreshToken(SQLModel, table=True):
    __tablename__ = "refresh_tokens"

    id: str = Field(primary_key=True)
    family_id: str = Field(foreign_key="session_families.id", index=True)
    token_hash: str = Field(unique=True, index=True)
    expires_at: datetime
    used_at: datetime | None = Field(default=None)
    revoked_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class Invitation(SQLModel, table=True):
    __tablename__ = "invitations"

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    email: str = Field(index=True)
    role: str = Field(default="AP_ANALYST")
    approval_limit_paise: int = Field(default=5000000)
    token_hash: str = Field(unique=True, index=True)
    invited_by_user_id: str = Field(foreign_key="users.id")
    expires_at: datetime
    accepted_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class EmailVerificationToken(SQLModel, table=True):
    __tablename__ = "email_verification_tokens"

    id: str = Field(primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    token_hash: str = Field(unique=True, index=True)
    expires_at: datetime
    used_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class PasswordResetToken(SQLModel, table=True):
    __tablename__ = "password_reset_tokens"

    id: str = Field(primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    token_hash: str = Field(unique=True, index=True)
    expires_at: datetime
    used_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class MemoryBankMapping(SQLModel, table=True):
    __tablename__ = "memory_bank_mappings"

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", unique=True, index=True)
    bank_id: str = Field(unique=True)
    created_at: datetime = Field(default_factory=utc_now)


# ---------------------------------------------------------------------------
# Tenant-Scoped Operational Entities (org_id + Composite FKs + RLS)
# ---------------------------------------------------------------------------


class Vendor(SQLModel, table=True):
    __tablename__ = "vendors"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_vendors_org_id"),
        UniqueConstraint("org_id", "vendor_code", name="uq_vendors_org_code"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    name: str = Field(index=True)
    vendor_code: str | None = Field(default=None, index=True)
    legal_name: str = Field(default="")
    trading_name: str = Field(default="")
    gstin: str = Field(default="")
    pan_encrypted: str | None = Field(default=None)
    pan_masked: str = Field(default="")
    registered_address: str = Field(default="")
    billing_address: str = Field(default="")
    contact_name: str = Field(default="")
    contact_email: str = Field(default="")
    contact_phone: str = Field(default="")
    currency: str = Field(default="INR")
    msme_category: str = Field(default="none")
    msme_verified: bool = Field(default=False)
    bank_account_encrypted: str | None = Field(default=None)
    bank_account_masked: str = Field(default="")
    bank_ifsc: str = Field(default="")
    bank_beneficiary_name: str = Field(default="")
    registration_status: str = Field(default="registered")
    written_terms: str = Field(default="Net 30")
    active: bool = Field(default=True)
    archived_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class VendorBankChangeRequest(SQLModel, table=True):
    __tablename__ = "vendor_bank_change_requests"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_vbcr_org_vendor",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    vendor_id: str = Field(index=True)
    requested_by_user_id: str = Field(foreign_key="users.id")
    new_bank_account_encrypted: str
    new_bank_account_masked: str
    new_bank_ifsc: str
    new_beneficiary_name: str
    status: str = Field(default="pending_approval", index=True)
    reviewed_by_user_id: str | None = Field(default=None, foreign_key="users.id")
    review_note: str = Field(default="")
    reviewed_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class PurchaseOrder(SQLModel, table=True):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_po_org_id"),
        UniqueConstraint("org_id", "po_number", name="uq_po_org_number"),
        ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_po_org_vendor",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    vendor_id: str = Field(index=True)
    po_number: str | None = Field(default=None, index=True)
    status: str = Field(default="issued", index=True)
    currency: str = Field(default="INR")
    discount_paise: int = Field(default=0)
    tax_paise: int = Field(default=0)
    total_paise: int
    expected_delivery_date: datetime | None = Field(default=None)
    notes: str = Field(default="")
    revision_number: int = Field(default=1)
    issued_at: datetime | None = Field(default=None)
    issued_by_user_id: str | None = Field(default=None)
    document_id: str | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class POItem(SQLModel, table=True):
    __tablename__ = "po_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "po_id"],
            ["purchase_orders.org_id", "purchase_orders.id"],
            name="fk_po_items_org_po",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    po_id: str = Field(index=True)
    line_ref: str
    description: str
    uom: str = Field(default="EA")
    ordered_qty: int
    received_qty: int = Field(default=0)
    unit_price_paise: int
    discount_paise: int = Field(default=0)
    tax_bps: int = Field(default=1800)


class GoodsReceiptNote(SQLModel, table=True):
    __tablename__ = "goods_receipt_notes"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_grn_org_id"),
        UniqueConstraint("org_id", "grn_number", name="uq_grn_org_number"),
        ForeignKeyConstraint(
            ["org_id", "po_id"],
            ["purchase_orders.org_id", "purchase_orders.id"],
            name="fk_grn_org_po",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    po_id: str = Field(index=True)
    grn_number: str | None = Field(default=None, index=True)
    delivery_ref: str = Field(default="")
    warehouse_location: str = Field(default="Main Warehouse")
    verification_status: str = Field(default="verified")
    document_id: str | None = Field(default=None)
    notes: str = Field(default="")
    accepted_date: datetime
    created_at: datetime = Field(default_factory=utc_now)


class GRNItem(SQLModel, table=True):
    __tablename__ = "grn_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "grn_id"],
            ["goods_receipt_notes.org_id", "goods_receipt_notes.id"],
            name="fk_grn_items_org_grn",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    grn_id: str = Field(index=True)
    line_ref: str
    received_qty: int
    rejected_qty: int = Field(default=0)


class Invoice(SQLModel, table=True):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_invoices_org_id"),
        ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_invoices_org_vendor",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    vendor_id: str = Field(index=True)
    po_id: str | None = Field(default=None, index=True)
    invoice_number: str
    normalized_invoice_number: str = Field(index=True)
    invoice_date: datetime
    due_date: datetime
    currency: str = Field(default="INR")
    discount_paise: int = Field(default=0)
    subtotal_paise: int
    tax_paise: int
    total_paise: int
    source_type: str = Field(default="manual")
    document_id: str | None = Field(default=None, index=True)
    extraction_status: str = Field(default="verified")
    verification_status: str = Field(default="verified")
    revision_of_invoice_id: str | None = Field(default=None)
    note_type: str = Field(default="standard")
    created_at: datetime = Field(default_factory=utc_now)


class InvoiceItem(SQLModel, table=True):
    __tablename__ = "invoice_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "invoice_id"],
            ["invoices.org_id", "invoices.id"],
            name="fk_invoice_items_org_inv",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    invoice_id: str = Field(index=True)
    line_ref: str
    description: str
    qty: int
    unit_price_paise: int
    extra_charge_paise: int = Field(default=0)
    tax_paise: int = Field(default=0)


class Policy(SQLModel, table=True):
    __tablename__ = "policies"
    __table_args__ = (UniqueConstraint("org_id", "version", name="uq_policy_org_version"),)

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    version: str = Field(index=True)
    effective_from: datetime
    is_current: bool = Field(default=True, index=True)
    rate_tolerance_bps: int = Field(default=100)
    extra_charge_limit_paise: int = Field(default=100000)
    require_grn: bool = Field(default=True)
    deadline_warning_days: int = Field(default=3)


class Reviewer(SQLModel, table=True):
    __tablename__ = "reviewers"

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    name: str
    role: str
    approval_limit_paise: int
    active: bool = Field(default=True)


class ExceptionCase(SQLModel, table=True):
    __tablename__ = "exception_cases"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_exc_org_id"),
        ForeignKeyConstraint(
            ["org_id", "invoice_id"],
            ["invoices.org_id", "invoices.id"],
            name="fk_exc_org_invoice",
        ),
        ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_exc_org_vendor",
        ),
        Index("ix_exception_status_type", "status", "primary_type"),
        Index("ix_exception_created_at", "created_at"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    invoice_id: str = Field(unique=True, index=True)
    vendor_id: str = Field(index=True)
    primary_type: str = Field(index=True)
    findings_json: list[dict] = Field(default_factory=list, sa_column=Column(JSON))
    severity: str = Field(default="medium", index=True)
    status: str = Field(default="open", index=True)
    is_historical_seed: bool = Field(default=False, index=True)
    version: int = Field(default=1)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class Proposal(SQLModel, table=True):
    __tablename__ = "proposals"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_prop_org_id"),
        ForeignKeyConstraint(
            ["org_id", "case_id"],
            ["exception_cases.org_id", "exception_cases.id"],
            name="fk_prop_org_case",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    case_id: str = Field(index=True)
    model: str
    memory_mode: str
    raw_action: str
    final_action: str
    rationale: str
    cited_memory_ids_json: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    evidence_status: str
    compliance_flags_json: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    safety_flags_json: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    retrieved_evidence_json: list[dict] = Field(default_factory=list, sa_column=Column(JSON))
    gate_overridden: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utc_now)


class Decision(SQLModel, table=True):
    __tablename__ = "decisions"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_dec_org_id"),
        UniqueConstraint("org_id", "idempotency_key", name="uq_dec_org_idem"),
        ForeignKeyConstraint(
            ["org_id", "case_id"],
            ["exception_cases.org_id", "exception_cases.id"],
            name="fk_dec_org_case",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    case_id: str = Field(index=True)
    proposal_id: str | None = Field(default=None)
    reviewer_id: str
    policy_version: str
    action: str
    reason: str
    verified_outcome: str | None = Field(default=None)
    idempotency_key: str = Field(index=True)
    created_at: datetime = Field(default_factory=utc_now)


class MemoryOperation(SQLModel, table=True):
    __tablename__ = "memory_operations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "decision_id"],
            ["decisions.org_id", "decisions.id"],
            name="fk_mop_org_decision",
        ),
        ForeignKeyConstraint(
            ["org_id", "case_id"],
            ["exception_cases.org_id", "exception_cases.id"],
            name="fk_mop_org_case",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    decision_id: str = Field(index=True)
    case_id: str = Field(index=True)
    bank_id: str
    document_id: str
    status: str = Field(default="pending", index=True)
    provider_operation_id: str | None = Field(default=None)
    retry_count: int = Field(default=0)
    last_error: str | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class AuditEvent(SQLModel, table=True):
    __tablename__ = "audit_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "case_id"],
            ["exception_cases.org_id", "exception_cases.id"],
            name="fk_aud_org_case",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    case_id: str | None = Field(default=None, index=True)
    entity_type: str | None = Field(default=None, index=True)
    entity_id: str | None = Field(default=None, index=True)
    event_type: str = Field(index=True)
    actor: str
    payload_json: dict = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utc_now, index=True)


class EvaluationRun(SQLModel, table=True):
    __tablename__ = "evaluation_runs"

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    seed: int
    dataset_version: str
    model: str
    bank_id: str
    status: str = Field(default="pending", index=True)
    metrics_json: dict = Field(default_factory=dict, sa_column=Column(JSON))
    error_message: str | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class EvaluationResult(SQLModel, table=True):
    __tablename__ = "evaluation_results"

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    run_id: str = Field(foreign_key="evaluation_runs.id", index=True)
    round_num: int
    case_id: str
    is_held_out: bool = Field(default=False)
    expected_action: str
    off_action: str | None = Field(default=None)
    on_action: str | None = Field(default=None)
    off_correct: bool = Field(default=False)
    on_correct: bool = Field(default=False)
    on_evidence_count: int = Field(default=0)
    on_evidence_status: str | None = Field(default=None)
    citation_valid_count: int = Field(default=0)
    citation_total_count: int = Field(default=0)
    safety_json: dict = Field(default_factory=dict, sa_column=Column(JSON))
    latency_ms: int = Field(default=0)
    degraded: bool = Field(default=False)


# ---------------------------------------------------------------------------
# ERP-B Document Storage & Durable Processing Pipeline
# ---------------------------------------------------------------------------


class Document(SQLModel, table=True):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("org_id", "id", name="uq_documents_org_id"),)

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    entity_type: str = Field(default="inbox", index=True)
    entity_id: str | None = Field(default=None, index=True)
    filename: str
    content_type: str
    size_bytes: int
    sha256_hash: str = Field(index=True)
    storage_bucket: str
    storage_key: str
    current_version: int = Field(default=1)
    scan_status: str = Field(default="pending", index=True)
    pipeline_status: str = Field(default="pending", index=True)
    extraction_method: str = Field(default="none")
    extraction_confidence: float | None = Field(default=None)
    extracted_json: dict = Field(default_factory=dict, sa_column=Column(JSON))
    validation_findings_json: list[dict] = Field(default_factory=list, sa_column=Column(JSON))
    uploaded_by_user_id: str | None = Field(default=None)
    verified_by_user_id: str | None = Field(default=None)
    verified_at: datetime | None = Field(default=None)
    archived_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class DocumentVersion(SQLModel, table=True):
    __tablename__ = "document_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "document_id"],
            ["documents.org_id", "documents.id"],
            name="fk_docver_org_doc",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    document_id: str = Field(index=True)
    version_number: int
    sha256_hash: str
    storage_key: str
    size_bytes: int
    uploaded_by_user_id: str | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class DocumentJob(SQLModel, table=True):
    __tablename__ = "document_jobs"
    __table_args__ = (
        UniqueConstraint("org_id", "idempotency_key", name="uq_docjob_org_idem"),
        ForeignKeyConstraint(
            ["org_id", "document_id"],
            ["documents.org_id", "documents.id"],
            name="fk_docjob_org_doc",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    document_id: str = Field(index=True)
    status: str = Field(default="pending", index=True)
    attempts: int = Field(default=0)
    max_attempts: int = Field(default=3)
    lease_owner: str | None = Field(default=None)
    lease_expires_at: datetime | None = Field(default=None, index=True)
    last_error: str | None = Field(default=None)
    idempotency_key: str = Field(index=True)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


# ---------------------------------------------------------------------------
# ERP-C Deterministic Double-Entry Accounting Engine
# ---------------------------------------------------------------------------


class Account(SQLModel, table=True):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_accounts_org_id"),
        UniqueConstraint("org_id", "code", name="uq_accounts_org_code"),
        ForeignKeyConstraint(
            ["org_id", "parent_account_id"],
            ["accounts.org_id", "accounts.id"],
            name="fk_accounts_org_parent",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    code: str = Field(index=True)
    name: str
    account_type: str = Field(index=True)  # asset | liability | equity | income | expense
    parent_account_id: str | None = Field(default=None, index=True)
    is_control_account: bool = Field(default=False)
    is_postable: bool = Field(default=True)
    normal_balance: str = Field(default="debit")  # debit | credit
    currency_restriction: str | None = Field(default=None)
    status: str = Field(default="active", index=True)  # active | archived
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class FiscalYear(SQLModel, table=True):
    __tablename__ = "fiscal_years"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_fy_org_id"),
        UniqueConstraint("org_id", "name", name="uq_fy_org_name"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    name: str
    start_date: date
    end_date: date
    status: str = Field(default="open", index=True)  # open | closed
    created_at: datetime = Field(default_factory=utc_now)


class AccountingPeriod(SQLModel, table=True):
    __tablename__ = "accounting_periods"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_period_org_id"),
        UniqueConstraint("org_id", "fiscal_year_id", "period_number", name="uq_period_fy_num"),
        ForeignKeyConstraint(
            ["org_id", "fiscal_year_id"],
            ["fiscal_years.org_id", "fiscal_years.id"],
            name="fk_period_org_fy",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    fiscal_year_id: str = Field(index=True)
    name: str
    period_number: int
    start_date: date = Field(index=True)
    end_date: date = Field(index=True)
    status: str = Field(default="open", index=True)  # open | closed | locked
    closed_by_user_id: str | None = Field(default=None)
    closed_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class Journal(SQLModel, table=True):
    __tablename__ = "journals"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_journals_org_id"),
        UniqueConstraint("org_id", "journal_number", name="uq_journals_org_number"),
        ForeignKeyConstraint(
            ["org_id", "period_id"],
            ["accounting_periods.org_id", "accounting_periods.id"],
            name="fk_journals_org_period",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    journal_number: str = Field(index=True)
    journal_type: str = Field(default="manual", index=True)
    transaction_date: date = Field(index=True)
    period_id: str = Field(index=True)
    description: str
    source_type: str | None = Field(default=None, index=True)
    source_id: str | None = Field(default=None, index=True)
    idempotency_key: str | None = Field(default=None, index=True)
    currency: str = Field(default="INR")
    exchange_rate: Decimal = Field(
        default=Decimal("1.000000"),
        sa_column=Column(Numeric(18, 6), nullable=False),
    )
    status: str = Field(default="draft", index=True)  # draft | posted | reversed
    created_by_user_id: str = Field(foreign_key="users.id")
    posted_by_user_id: str | None = Field(default=None, foreign_key="users.id")
    posted_at: datetime | None = Field(default=None, index=True)
    reversed_journal_id: str | None = Field(default=None)
    reversed_by_journal_id: str | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class JournalLine(SQLModel, table=True):
    __tablename__ = "journal_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "journal_id"],
            ["journals.org_id", "journals.id"],
            name="fk_jline_org_journal",
        ),
        ForeignKeyConstraint(
            ["org_id", "account_id"],
            ["accounts.org_id", "accounts.id"],
            name="fk_jline_org_account",
        ),
        CheckConstraint("debit_paise >= 0 AND credit_paise >= 0", name="ck_jline_nonneg"),
        CheckConstraint(
            "(debit_paise > 0 AND credit_paise = 0) OR (credit_paise > 0 AND debit_paise = 0)",
            name="ck_jline_dc_exclusive",
        ),
        CheckConstraint(
            "(functional_debit_paise > 0 AND functional_credit_paise = 0) "
            "OR (functional_credit_paise > 0 AND functional_debit_paise = 0)",
            name="ck_jline_func_dc_exclusive",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    journal_id: str = Field(index=True)
    line_number: int
    account_id: str = Field(index=True)
    debit_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    credit_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    transaction_currency: str = Field(default="INR")
    functional_debit_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    functional_credit_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    description: str = Field(default="")
    vendor_id: str | None = Field(default=None, index=True)
    customer_ref: str | None = Field(default=None)
    cost_center: str | None = Field(default=None)


class PostingIdempotencyRecord(SQLModel, table=True):
    __tablename__ = "posting_idempotency_records"
    __table_args__ = (
        UniqueConstraint("org_id", "idempotency_key", name="uq_post_idem_org_key"),
        ForeignKeyConstraint(
            ["org_id", "journal_id"],
            ["journals.org_id", "journals.id"],
            name="fk_post_idem_org_journal",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    idempotency_key: str = Field(index=True)
    source_type: str
    source_id: str
    journal_id: str
    created_at: datetime = Field(default_factory=utc_now)
