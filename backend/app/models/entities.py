from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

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
    tax_review_status: str = Field(default="pending")
    exception_status: str = Field(default="none")
    approval_status: str = Field(default="not_submitted")
    posting_status: str = Field(default="unposted")
    payment_status: str = Field(default="unpaid")
    settlement_status: str = Field(default="unsettled")
    approved_amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    posted_journal_id: str | None = Field(default=None)
    department: str = Field(default="general")
    cost_center: str = Field(default="default")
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


# ---------------------------------------------------------------------------
# ERP-D Versioned Indian Tax & Compliance Engine
# ---------------------------------------------------------------------------


class RegulatorySource(SQLModel, table=True):
    __tablename__ = "regulatory_sources"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_reg_src_org_id"),
        UniqueConstraint("org_id", "legislation_ref", name="uq_reg_src_org_ref"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    source_url: str
    legislation_ref: str
    effective_date: date
    expiry_date: date | None = Field(default=None)
    transaction_category: str
    last_verified_date: date
    professional_review_status: str = Field(default="pending_ca_review")
    notes: str = Field(default="")
    created_at: datetime = Field(default_factory=utc_now)


class TaxRegime(SQLModel, table=True):
    __tablename__ = "tax_regimes"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_tax_regime_org_id"),
        UniqueConstraint("org_id", "code", name="uq_tax_regime_org_code"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    code: str = Field(index=True)  # gst_2017 | it_act_1961 | it_act_2025
    name: str
    tax_domain: str = Field(index=True)  # gst | tds
    effective_from: date
    effective_to: date | None = Field(default=None)
    description: str = Field(default="")
    created_at: datetime = Field(default_factory=utc_now)


class TaxCategory(SQLModel, table=True):
    __tablename__ = "tax_categories"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_tax_cat_org_id"),
        UniqueConstraint("org_id", "code", name="uq_tax_cat_org_code"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    code: str = Field(index=True)
    name: str
    tax_domain: str = Field(index=True)  # gst | tds
    description: str = Field(default="")
    created_at: datetime = Field(default_factory=utc_now)


class TaxRuleVersion(SQLModel, table=True):
    __tablename__ = "tax_rule_versions"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_tax_rule_org_id"),
        ForeignKeyConstraint(
            ["org_id", "regime_id"],
            ["tax_regimes.org_id", "tax_regimes.id"],
            name="fk_tax_rule_org_regime",
        ),
        ForeignKeyConstraint(
            ["org_id", "category_id"],
            ["tax_categories.org_id", "tax_categories.id"],
            name="fk_tax_rule_org_cat",
        ),
        ForeignKeyConstraint(
            ["org_id", "regulatory_source_id"],
            ["regulatory_sources.org_id", "regulatory_sources.id"],
            name="fk_tax_rule_org_regsrc",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    regime_id: str = Field(index=True)
    category_id: str = Field(index=True)
    regulatory_source_id: str = Field(index=True)
    version_number: int = Field(default=1)
    section_code: str = Field(index=True)
    traces_payment_code: str | None = Field(default=None)
    return_form: str | None = Field(default=None)
    description: str = Field(default="")
    effective_from: date = Field(index=True)
    effective_to: date | None = Field(default=None, index=True)
    status: str = Field(default="draft", index=True)  # draft | reviewed | active | superseded
    is_rcm: bool = Field(default=False)
    is_itc_blocked_17_5: bool = Field(default=False)
    single_txn_threshold_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    annual_threshold_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    higher_rate_no_pan_bps: int = Field(default=2000)
    created_by_user_id: str = Field(foreign_key="users.id")
    reviewed_by_user_id: str | None = Field(default=None, foreign_key="users.id")
    activated_by_user_id: str | None = Field(default=None, foreign_key="users.id")
    activated_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class TaxRate(SQLModel, table=True):
    __tablename__ = "tax_rates"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "rule_version_id"],
            ["tax_rule_versions.org_id", "tax_rule_versions.id"],
            name="fk_tax_rate_org_rule",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    rule_version_id: str = Field(index=True)
    component_code: str = Field(
        index=True
    )  # CGST | SGST | UTGST | IGST | CESS | TDS_IND_HUF | TDS_OTHER
    rate_bps: int = Field(default=0)
    cess_bps: int = Field(default=0)


class HSNClassification(SQLModel, table=True):
    __tablename__ = "hsn_classifications"
    __table_args__ = (
        UniqueConstraint("org_id", "code", "effective_from", name="uq_hsn_org_code_eff"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    code: str = Field(index=True)
    description: str
    gst_category: str = Field(
        default="standard"
    )  # standard | exempt | nil_rated | zero_rated | non_gst
    gst_rate_bps: int = Field(default=1800)
    cess_bps: int = Field(default=0)
    is_rcm_applicable: bool = Field(default=False)
    is_itc_blocked_17_5: bool = Field(default=False)
    effective_from: date
    effective_to: date | None = Field(default=None)


class SACClassification(SQLModel, table=True):
    __tablename__ = "sac_classifications"
    __table_args__ = (
        UniqueConstraint("org_id", "code", "effective_from", name="uq_sac_org_code_eff"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    code: str = Field(index=True)
    description: str
    gst_category: str = Field(default="standard")
    gst_rate_bps: int = Field(default=1800)
    cess_bps: int = Field(default=0)
    is_rcm_applicable: bool = Field(default=False)
    is_itc_blocked_17_5: bool = Field(default=False)
    effective_from: date
    effective_to: date | None = Field(default=None)


class OrgTaxRegistration(SQLModel, table=True):
    __tablename__ = "org_tax_registrations"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_org_tax_reg_org_id"),
        UniqueConstraint("org_id", "gstin", name="uq_org_tax_reg_gstin"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    location_name: str
    gstin: str = Field(index=True)
    state_code: str = Field(index=True)
    is_union_territory: bool = Field(default=False)
    is_primary: bool = Field(default=False)
    pan_masked: str = Field(default="")
    tan: str = Field(default="")
    composition_scheme: bool = Field(default=False)
    active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)


class TaxCalculation(SQLModel, table=True):
    __tablename__ = "tax_calculations"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_tax_calc_org_id"),
        ForeignKeyConstraint(
            ["org_id", "invoice_id"],
            ["invoices.org_id", "invoices.id"],
            name="fk_tax_calc_org_invoice",
        ),
        ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_tax_calc_org_vendor",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    invoice_id: str = Field(index=True)
    vendor_id: str = Field(index=True)
    tax_domain: str = Field(index=True)  # gst | tds
    rule_version_id: str | None = Field(default=None, index=True)
    regime_code: str = Field(default="")
    statutory_ref: str = Field(default="")
    effective_date: date
    trigger_event_date: date | None = Field(default=None)
    pricing_mode: str = Field(default="exclusive")  # exclusive | inclusive
    place_of_supply_state: str = Field(default="")
    supplier_state: str = Field(default="")
    supply_type: str = Field(default="intra_state")
    is_reverse_charge: bool = Field(default=False)
    taxable_base_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    tax_amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    cgst_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    sgst_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    utgst_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    igst_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    cess_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    vendor_reported_tax_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    difference_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    rounding_note: str = Field(default="Decimal ROUND_HALF_UP to integer paise")
    explanation: str = Field(default="")
    validation_findings_json: list[dict] = Field(default_factory=list, sa_column=Column(JSON))
    professional_review_status: str = Field(default="pending_ca_review")
    status: str = Field(default="computed", index=True)  # computed | unsupported | reviewed
    created_by_user_id: str = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)


class TaxCalculationLine(SQLModel, table=True):
    __tablename__ = "tax_calculation_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "tax_calculation_id"],
            ["tax_calculations.org_id", "tax_calculations.id"],
            name="fk_tax_calc_line_org_calc",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    tax_calculation_id: str = Field(index=True)
    line_ref: str
    hsn_sac_code: str = Field(default="")
    tax_category: str = Field(default="standard")
    taxable_base_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    applied_rate_bps: int = Field(default=0)
    tax_amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    cgst_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    sgst_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    utgst_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    igst_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    cess_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))


class TaxLiability(SQLModel, table=True):
    __tablename__ = "tax_liabilities"
    __table_args__ = (
        UniqueConstraint("org_id", "idempotency_key", name="uq_tax_liab_org_idem"),
        ForeignKeyConstraint(
            ["org_id", "tax_calculation_id"],
            ["tax_calculations.org_id", "tax_calculations.id"],
            name="fk_tax_liab_org_calc",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    tax_calculation_id: str = Field(index=True)
    invoice_id: str = Field(index=True)
    liability_type: str = Field(index=True)  # rcm_output | tds_payable | gst_output
    amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    status: str = Field(default="accrued", index=True)
    idempotency_key: str = Field(index=True)
    created_at: datetime = Field(default_factory=utc_now)


class InputTaxCredit(SQLModel, table=True):
    __tablename__ = "input_tax_credits"
    __table_args__ = (
        UniqueConstraint("org_id", "invoice_id", name="uq_itc_org_invoice"),
        ForeignKeyConstraint(
            ["org_id", "tax_calculation_id"],
            ["tax_calculations.org_id", "tax_calculations.id"],
            name="fk_itc_org_calc",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    tax_calculation_id: str = Field(index=True)
    invoice_id: str = Field(index=True)
    # potentially_eligible | pending_docs | eligible | ineligible | blocked_17_5 | reversed
    eligibility_status: str = Field(default="potentially_eligible", index=True)
    gstr2b_status: str = Field(default="unmatched", index=True)  # unmatched | matched | mismatch
    eligible_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    ineligible_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    reversed_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    reclaimed_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    reason: str = Field(default="")
    updated_at: datetime = Field(default_factory=utc_now)


class TaxCertificate(SQLModel, table=True):
    __tablename__ = "tax_certificates"
    __table_args__ = (
        UniqueConstraint("org_id", "certificate_number", name="uq_tax_cert_org_num"),
        ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_tax_cert_org_vendor",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    vendor_id: str = Field(index=True)
    certificate_number: str
    section_code: str
    reduced_rate_bps: int = Field(default=0)
    valid_from: date
    valid_to: date
    limit_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    utilized_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    status: str = Field(default="active", index=True)
    created_at: datetime = Field(default_factory=utc_now)


class TDSDeduction(SQLModel, table=True):
    __tablename__ = "tds_deductions"
    __table_args__ = (
        UniqueConstraint("org_id", "idempotency_key", name="uq_tds_ded_org_idem"),
        ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_tds_org_vendor",
        ),
        ForeignKeyConstraint(
            ["org_id", "invoice_id"],
            ["invoices.org_id", "invoices.id"],
            name="fk_tds_org_invoice",
        ),
        ForeignKeyConstraint(
            ["org_id", "rule_version_id"],
            ["tax_rule_versions.org_id", "tax_rule_versions.id"],
            name="fk_tds_org_rule",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    tax_calculation_id: str = Field(index=True)
    vendor_id: str = Field(index=True)
    invoice_id: str = Field(index=True)
    rule_version_id: str = Field(index=True)
    fiscal_year: str = Field(index=True)
    credit_date: date
    payment_date: date | None = Field(default=None)
    trigger_event_date: date = Field(index=True)
    regime_code: str
    section_code: str
    traces_payment_code: str | None = Field(default=None)
    return_form: str = Field(default="26Q")
    deductee_type: str = Field(
        default="company_firm"
    )  # individual_huf | company_firm | non_resident
    pan_available: bool = Field(default=True)
    lower_deduction_cert_id: str | None = Field(default=None)
    gross_amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    cumulative_fy_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    tds_rate_bps: int = Field(default=0)
    tds_amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    status: str = Field(default="computed", index=True)
    idempotency_key: str = Field(index=True)
    created_at: datetime = Field(default_factory=utc_now)


class CompliancePeriod(SQLModel, table=True):
    __tablename__ = "compliance_periods"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_comp_per_org_id"),
        UniqueConstraint("org_id", "tax_domain", "period_code", name="uq_comp_per_org_dom_code"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    period_code: str = Field(index=True)
    tax_domain: str = Field(index=True)
    fiscal_year: str
    start_date: date
    end_date: date
    status: str = Field(default="open", index=True)


class TaxReconciliationRecord(SQLModel, table=True):
    __tablename__ = "tax_reconciliation_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "compliance_period_id"],
            ["compliance_periods.org_id", "compliance_periods.id"],
            name="fk_tax_recon_org_per",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    compliance_period_id: str | None = Field(default=None, index=True)
    source_type: str = Field(default="gstr2b_csv")
    supplier_gstin: str = Field(default="")
    invoice_number: str = Field(default="")
    invoice_date: date | None = Field(default=None)
    taxable_value_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    igst_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    cgst_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    sgst_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    cess_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    matched_invoice_id: str | None = Field(default=None, index=True)
    match_status: str = Field(default="missing_in_books", index=True)
    discrepancy_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    raw_payload_json: dict = Field(default_factory=dict, sa_column=Column(JSON))
    imported_at: datetime = Field(default_factory=utc_now)


# ---------------------------------------------------------------------------
# ERP-E Accounts Payable, Approval Workflows & Payment Management
# ---------------------------------------------------------------------------


class ApprovalWorkflow(SQLModel, table=True):
    __tablename__ = "approval_workflows"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_awf_org_id"),
        UniqueConstraint("org_id", "name", name="uq_awf_org_name"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    name: str
    description: str = Field(default="")
    active_version_id: str | None = Field(default=None)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)


class ApprovalWorkflowVersion(SQLModel, table=True):
    __tablename__ = "approval_workflow_versions"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_awfv_org_id"),
        ForeignKeyConstraint(
            ["org_id", "workflow_id"],
            ["approval_workflows.org_id", "approval_workflows.id"],
            name="fk_awfv_org_wf",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    workflow_id: str = Field(index=True)
    version_number: int = Field(default=1)
    status: str = Field(default="draft", index=True)  # draft | active | superseded
    min_amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    max_amount_paise: int | None = Field(default=None, sa_column=Column(BigInteger, nullable=True))
    department: str = Field(default="any")
    cost_center: str = Field(default="any")
    require_maker_checker: bool = Field(default=True)
    created_by_user_id: str = Field(foreign_key="users.id")
    activated_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class ApprovalStep(SQLModel, table=True):
    __tablename__ = "approval_steps"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "workflow_version_id"],
            ["approval_workflow_versions.org_id", "approval_workflow_versions.id"],
            name="fk_astep_org_wfv",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    workflow_version_id: str = Field(index=True)
    step_order: int
    required_role: str
    min_amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    sla_hours: int = Field(default=48)
    escalate_to_role: str = Field(default="FINANCE_ADMIN")


class ApprovalInstance(SQLModel, table=True):
    __tablename__ = "approval_instances"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_ains_org_id"),
        ForeignKeyConstraint(
            ["org_id", "invoice_id"],
            ["invoices.org_id", "invoices.id"],
            name="fk_ains_org_invoice",
        ),
        ForeignKeyConstraint(
            ["org_id", "workflow_version_id"],
            ["approval_workflow_versions.org_id", "approval_workflow_versions.id"],
            name="fk_ains_org_wfv",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    invoice_id: str = Field(index=True)
    workflow_version_id: str = Field(index=True)
    current_step_order: int = Field(default=1)
    status: str = Field(
        default="pending", index=True
    )  # pending | approved | rejected | invalidated | escalated
    material_hash: str
    submitted_by_user_id: str = Field(foreign_key="users.id")
    deadline_at: datetime | None = Field(default=None)
    completed_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class ApprovalDecision(SQLModel, table=True):
    __tablename__ = "approval_decisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "instance_id"],
            ["approval_instances.org_id", "approval_instances.id"],
            name="fk_adec_org_ins",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    instance_id: str = Field(index=True)
    step_order: int
    actor_user_id: str = Field(foreign_key="users.id")
    delegated_from_user_id: str | None = Field(default=None, foreign_key="users.id")
    decision: str  # approved | rejected | escalated
    comment: str = Field(default="")
    created_at: datetime = Field(default_factory=utc_now)


class Delegation(SQLModel, table=True):
    __tablename__ = "delegations"

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    delegator_user_id: str = Field(foreign_key="users.id", index=True)
    delegate_user_id: str = Field(foreign_key="users.id", index=True)
    role_scope: str = Field(default="AP_LEAD")
    valid_from: date
    valid_to: date
    active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)


class Payable(SQLModel, table=True):
    __tablename__ = "payables"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_pay_org_id"),
        UniqueConstraint("org_id", "invoice_id", name="uq_pay_org_invoice"),
        ForeignKeyConstraint(
            ["org_id", "invoice_id"],
            ["invoices.org_id", "invoices.id"],
            name="fk_pay_org_invoice",
        ),
        ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_pay_org_vendor",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    invoice_id: str = Field(index=True)
    vendor_id: str = Field(index=True)
    currency: str = Field(default="INR")
    original_amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    approved_amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    posted_liability_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    tax_withheld_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    adjustment_net_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    reserved_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    settled_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    outstanding_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    disputed_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    due_date: date = Field(index=True)
    posted_journal_id: str | None = Field(default=None)
    status: str = Field(
        default="open", index=True
    )  # open | partially_paid | settled | disputed | reversed
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class PayableAdjustment(SQLModel, table=True):
    __tablename__ = "payable_adjustments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "payable_id"],
            ["payables.org_id", "payables.id"],
            name="fk_padj_org_payable",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    payable_id: str = Field(index=True)
    adjustment_type: str  # credit_note | debit_note | write_off | reversal
    amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    journal_id: str | None = Field(default=None)
    reason: str = Field(default="")
    created_by_user_id: str = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)


class PaymentBatch(SQLModel, table=True):
    __tablename__ = "payment_batches"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_pbatch_org_id"),
        UniqueConstraint("org_id", "batch_number", name="uq_pbatch_org_num"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    batch_number: str = Field(index=True)
    currency: str = Field(default="INR")
    total_amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    # draft | pending_authorization | authorized | exported | settlement_pending | settled | failed
    status: str = Field(default="draft", index=True)
    frozen_hash: str | None = Field(default=None)
    maker_user_id: str = Field(foreign_key="users.id")
    checker_user_id: str | None = Field(default=None, foreign_key="users.id")
    authorized_at: datetime | None = Field(default=None)
    exported_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class PaymentItem(SQLModel, table=True):
    __tablename__ = "payment_items"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_pitem_org_id"),
        UniqueConstraint("org_id", "payment_reference", name="uq_pitem_org_ref"),
        ForeignKeyConstraint(
            ["org_id", "batch_id"],
            ["payment_batches.org_id", "payment_batches.id"],
            name="fk_pitem_org_batch",
        ),
        ForeignKeyConstraint(
            ["org_id", "payable_id"],
            ["payables.org_id", "payables.id"],
            name="fk_pitem_org_payable",
        ),
        ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_pitem_org_vendor",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    batch_id: str = Field(index=True)
    payable_id: str = Field(index=True)
    vendor_id: str = Field(index=True)
    authorized_bank_masked: str = Field(default="")
    authorized_bank_ifsc: str = Field(default="")
    allocated_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    payment_reference: str = Field(index=True)
    status: str = Field(
        default="pending", index=True
    )  # pending | exported | settled | failed | cancelled
    failure_reason: str = Field(default="")


class PaymentAllocation(SQLModel, table=True):
    __tablename__ = "payment_allocations"
    __table_args__ = (
        UniqueConstraint("org_id", "idempotency_key", name="uq_palloc_org_idem"),
        ForeignKeyConstraint(
            ["org_id", "payable_id"],
            ["payables.org_id", "payables.id"],
            name="fk_palloc_org_payable",
        ),
        ForeignKeyConstraint(
            ["org_id", "payment_item_id"],
            ["payment_items.org_id", "payment_items.id"],
            name="fk_palloc_org_pitem",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    payable_id: str = Field(index=True)
    payment_item_id: str = Field(index=True)
    amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    status: str = Field(default="allocated", index=True)  # allocated | settled | reversed
    idempotency_key: str = Field(index=True)
    created_at: datetime = Field(default_factory=utc_now)


class PaymentReservation(SQLModel, table=True):
    __tablename__ = "payment_reservations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "payable_id"],
            ["payables.org_id", "payables.id"],
            name="fk_pres_org_payable",
        ),
        ForeignKeyConstraint(
            ["org_id", "payment_item_id"],
            ["payment_items.org_id", "payment_items.id"],
            name="fk_pres_org_pitem",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    payable_id: str = Field(index=True)
    payment_item_id: str = Field(index=True)
    amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    status: str = Field(default="active", index=True)  # active | settled | released
    created_at: datetime = Field(default_factory=utc_now)
    released_at: datetime | None = Field(default=None)


class PaymentExport(SQLModel, table=True):
    __tablename__ = "payment_exports"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "batch_id"],
            ["payment_batches.org_id", "payment_batches.id"],
            name="fk_pexp_org_batch",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    batch_id: str = Field(index=True)
    export_version: int = Field(default=1)
    format_code: str = Field(default="generic_csv_demo")
    sha256_checksum: str
    file_content_csv: str = Field(default="")
    exported_by_user_id: str = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)


class SettlementEvidence(SQLModel, table=True):
    __tablename__ = "settlement_evidences"
    __table_args__ = (
        UniqueConstraint("org_id", "idempotency_key", name="uq_settle_org_idem"),
        ForeignKeyConstraint(
            ["org_id", "batch_id"],
            ["payment_batches.org_id", "payment_batches.id"],
            name="fk_settle_org_batch",
        ),
        ForeignKeyConstraint(
            ["org_id", "payment_item_id"],
            ["payment_items.org_id", "payment_items.id"],
            name="fk_settle_org_pitem",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    batch_id: str = Field(index=True)
    payment_item_id: str = Field(index=True)
    settlement_date: date
    utr_reference: str = Field(index=True)
    confirmed_amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    evidence_note: str = Field(default="")
    status: str = Field(default="verified", index=True)  # verified | failed | reversed
    journal_id: str | None = Field(default=None)
    verified_by_user_id: str = Field(foreign_key="users.id")
    idempotency_key: str = Field(index=True)
    created_at: datetime = Field(default_factory=utc_now)


# ---------------------------------------------------------------------------
# ERP-F: Accounts Receivable, Banking & Bank Reconciliation
# ---------------------------------------------------------------------------


class Customer(SQLModel, table=True):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_customers_org_id"),
        UniqueConstraint("org_id", "customer_code", name="uq_customers_org_code"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    customer_code: str = Field(index=True)
    legal_name: str = Field(index=True)
    trading_name: str = Field(default="")
    gstin: str | None = Field(default=None, index=True)
    pan_encrypted: str | None = Field(default=None)
    pan_masked: str | None = Field(default=None)
    contact_name: str = Field(default="")
    contact_email: str = Field(default="")
    contact_phone: str = Field(default="")
    billing_address: str = Field(default="")
    shipping_address: str = Field(default="")
    payment_terms_days: int = Field(default=30)
    credit_limit_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    currency: str = Field(default="INR")
    status: str = Field(default="active", index=True)  # active | archived
    archived_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ARInvoice(SQLModel, table=True):
    __tablename__ = "ar_invoices"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_ar_inv_org_id"),
        UniqueConstraint("org_id", "invoice_number", name="uq_ar_inv_org_num"),
        ForeignKeyConstraint(
            ["org_id", "customer_id"],
            ["customers.org_id", "customers.id"],
            name="fk_ar_inv_org_cust",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    customer_id: str = Field(index=True)
    invoice_number: str = Field(index=True)
    note_type: str = Field(default="invoice")  # invoice | credit_note | debit_note
    parent_ar_invoice_id: str | None = Field(default=None)
    invoice_date: date
    due_date: date
    currency: str = Field(default="INR")
    subtotal_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    discount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    tax_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    total_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    hsn_sac_code: str = Field(default="998314")
    place_of_supply_state: str = Field(default="27")
    tax_regime_code: str = Field(default="")
    tax_statutory_ref: str = Field(default="")
    # uncalculated | calculated | unsupported | pending_ca_review
    tax_status: str = Field(default="uncalculated", index=True)
    # draft | approved | cancelled
    approval_status: str = Field(default="draft", index=True)
    # unrecognized | recognized
    revenue_status: str = Field(default="unrecognized", index=True)
    journal_id: str | None = Field(default=None)
    approved_by_user_id: str | None = Field(default=None, foreign_key="users.id")
    recognized_by_user_id: str | None = Field(default=None, foreign_key="users.id")
    recognized_at: datetime | None = Field(default=None)
    created_by_user_id: str = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ARInvoiceLine(SQLModel, table=True):
    __tablename__ = "ar_invoice_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "ar_invoice_id"],
            ["ar_invoices.org_id", "ar_invoices.id"],
            name="fk_ar_line_org_inv",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    ar_invoice_id: str = Field(index=True)
    line_ref: str = Field(default="10")
    description: str
    hsn_sac_code: str = Field(default="998314")
    qty: Decimal = Field(default=Decimal("1"), sa_column=Column(Numeric(14, 4), nullable=False))
    unit_price_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    discount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    tax_bps: int = Field(default=1800)
    tax_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    line_total_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))


class Receivable(SQLModel, table=True):
    __tablename__ = "receivables"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_recv_org_id"),
        UniqueConstraint("org_id", "ar_invoice_id", name="uq_recv_org_inv"),
        ForeignKeyConstraint(
            ["org_id", "customer_id"],
            ["customers.org_id", "customers.id"],
            name="fk_recv_org_cust",
        ),
        ForeignKeyConstraint(
            ["org_id", "ar_invoice_id"],
            ["ar_invoices.org_id", "ar_invoices.id"],
            name="fk_recv_org_inv",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    customer_id: str = Field(index=True)
    ar_invoice_id: str = Field(index=True)
    currency: str = Field(default="INR")
    original_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    posted_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    tax_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    credit_adj_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    debit_adj_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    allocated_receipt_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    writeoff_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    outstanding_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    disputed_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    due_date: date
    # open | partially_paid | paid | written_off | disputed | reversed
    status: str = Field(default="open", index=True)
    journal_id: str | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class CustomerReceipt(SQLModel, table=True):
    __tablename__ = "customer_receipts"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_rcpt_org_id"),
        UniqueConstraint("org_id", "idempotency_key", name="uq_rcpt_org_idem"),
        ForeignKeyConstraint(
            ["org_id", "customer_id"],
            ["customers.org_id", "customers.id"],
            name="fk_rcpt_org_cust",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    customer_id: str = Field(index=True)
    receipt_number: str = Field(index=True)
    receipt_date: date
    currency: str = Field(default="INR")
    amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    allocated_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    unallocated_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    payment_method: str = Field(default="bank_transfer")
    reference: str = Field(default="", index=True)
    utr_reference: str = Field(default="", index=True)
    bank_account_id: str | None = Field(default=None)
    is_advance: bool = Field(default=False)
    status: str = Field(default="posted", index=True)  # recorded | posted | reversed
    journal_id: str | None = Field(default=None)
    reversal_journal_id: str | None = Field(default=None)
    idempotency_key: str = Field(index=True)
    created_by_user_id: str = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)


class ReceiptAllocation(SQLModel, table=True):
    __tablename__ = "receipt_allocations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "receipt_id"],
            ["customer_receipts.org_id", "customer_receipts.id"],
            name="fk_ralloc_org_rcpt",
        ),
        ForeignKeyConstraint(
            ["org_id", "receivable_id"],
            ["receivables.org_id", "receivables.id"],
            name="fk_ralloc_org_recv",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    receipt_id: str = Field(index=True)
    receivable_id: str = Field(index=True)
    allocated_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    status: str = Field(default="active", index=True)  # active | reversed
    created_by_user_id: str = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)


class CustomerCredit(SQLModel, table=True):
    __tablename__ = "customer_credits"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "customer_id"],
            ["customers.org_id", "customers.id"],
            name="fk_ccred_org_cust",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    customer_id: str = Field(index=True)
    source_type: str = Field(default="overpayment")  # overpayment | advance | credit_note
    source_id: str = Field(index=True)
    currency: str = Field(default="INR")
    original_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    remaining_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    # available | exhausted | refunded | reversed
    status: str = Field(default="available", index=True)
    created_at: datetime = Field(default_factory=utc_now)


class ARCreditNote(SQLModel, table=True):
    __tablename__ = "ar_credit_notes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "customer_id"],
            ["customers.org_id", "customers.id"],
            name="fk_arcn_org_cust",
        ),
        ForeignKeyConstraint(
            ["org_id", "receivable_id"],
            ["receivables.org_id", "receivables.id"],
            name="fk_arcn_org_recv",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    customer_id: str = Field(index=True)
    ar_invoice_id: str = Field(index=True)
    receivable_id: str = Field(index=True)
    note_number: str = Field(index=True)
    note_type: str = Field(default="credit_note")  # credit_note | debit_note | write_off
    reason: str = Field(default="")
    amount_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    tax_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    total_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    status: str = Field(default="posted", index=True)  # draft | posted | reversed
    journal_id: str | None = Field(default=None)
    approved_by_user_id: str = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)


class BankAccount(SQLModel, table=True):
    __tablename__ = "bank_accounts"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_bank_acct_org_id"),
        UniqueConstraint("org_id", "account_code", name="uq_bank_acct_org_code"),
        ForeignKeyConstraint(
            ["org_id", "gl_account_id"],
            ["accounts.org_id", "accounts.id"],
            name="fk_bank_acct_org_gl",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    account_code: str = Field(index=True)
    bank_name: str
    account_number_masked: str
    account_number_encrypted: str = Field(default="")
    ifsc_code: str = Field(default="")
    currency: str = Field(default="INR")
    gl_account_id: str = Field(index=True)
    opening_balance_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    status: str = Field(default="active", index=True)  # active | pending_change | archived
    pending_change_json: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    maker_user_id: str = Field(foreign_key="users.id")
    checker_user_id: str | None = Field(default=None, foreign_key="users.id")
    change_approved_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class BankStatement(SQLModel, table=True):
    __tablename__ = "bank_statements"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_bstmt_org_id"),
        UniqueConstraint("org_id", "bank_account_id", "sha256", name="uq_bstmt_org_acct_sha"),
        ForeignKeyConstraint(
            ["org_id", "bank_account_id"],
            ["bank_accounts.org_id", "bank_accounts.id"],
            name="fk_bstmt_org_acct",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    bank_account_id: str = Field(index=True)
    document_id: str | None = Field(default=None)
    adapter_code: str = Field(default="generic_csv")
    filename: str
    sha256: str = Field(index=True)
    period_start: date
    period_end: date
    opening_balance_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    closing_balance_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    line_count: int = Field(default=0)
    # imported | quarantined | reconciling | reconciled
    status: str = Field(default="imported", index=True)
    validation_notes: str = Field(default="")
    imported_by_user_id: str = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)


class BankStatementLine(SQLModel, table=True):
    __tablename__ = "bank_statement_lines"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_bsline_org_id"),
        ForeignKeyConstraint(
            ["org_id", "statement_id"],
            ["bank_statements.org_id", "bank_statements.id"],
            name="fk_bsline_org_stmt",
        ),
        ForeignKeyConstraint(
            ["org_id", "bank_account_id"],
            ["bank_accounts.org_id", "bank_accounts.id"],
            name="fk_bsline_org_acct",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    statement_id: str = Field(index=True)
    bank_account_id: str = Field(index=True)
    line_number: int
    txn_date: date
    value_date: date
    description: str
    debit_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    credit_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    currency: str = Field(default="INR")
    reference: str = Field(default="", index=True)
    utr: str = Field(default="", index=True)
    running_balance_paise: int | None = Field(
        default=None, sa_column=Column(BigInteger, nullable=True)
    )
    # imported | unmatched | suggested_match | partially_matched | matched | confirmed | exception
    recon_status: str = Field(default="unmatched", index=True)
    matched_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    duplicate_candidate_of_id: str | None = Field(default=None)
    fingerprint: str = Field(default="", index=True)
    created_at: datetime = Field(default_factory=utc_now)


class ReconciliationMatch(SQLModel, table=True):
    __tablename__ = "reconciliation_matches"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_rmatch_org_id"),
        UniqueConstraint("org_id", "idempotency_key", name="uq_rmatch_org_idem"),
        ForeignKeyConstraint(
            ["org_id", "bank_account_id"],
            ["bank_accounts.org_id", "bank_accounts.id"],
            name="fk_rmatch_org_acct",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    bank_account_id: str = Field(index=True)
    # one_to_one | one_to_many | many_to_one | partial | bank_adjustment
    match_type: str = Field(default="one_to_one")
    # existing_posted_txn | unrecorded_settlement | bank_adjustment
    match_category: str = Field(default="existing_posted_txn")
    # suggested | confirmed | rejected | unmatched | reversed
    status: str = Field(default="suggested", index=True)
    confidence_score: Decimal = Field(
        default=Decimal("0"), sa_column=Column(Numeric(5, 4), nullable=False)
    )
    total_statement_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    total_ledger_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    variance_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    explanation: str = Field(default="")
    hindsight_memory_id: str | None = Field(default=None)
    journal_id: str | None = Field(default=None)
    reversal_journal_id: str | None = Field(default=None)
    confirmed_by_user_id: str | None = Field(default=None, foreign_key="users.id")
    confirmed_at: datetime | None = Field(default=None)
    unmatched_by_user_id: str | None = Field(default=None, foreign_key="users.id")
    unmatched_at: datetime | None = Field(default=None)
    idempotency_key: str = Field(index=True)
    created_at: datetime = Field(default_factory=utc_now)


class ReconciliationAllocation(SQLModel, table=True):
    __tablename__ = "reconciliation_allocations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "match_id"],
            ["reconciliation_matches.org_id", "reconciliation_matches.id"],
            name="fk_ralloc2_org_match",
        ),
        ForeignKeyConstraint(
            ["org_id", "statement_line_id"],
            ["bank_statement_lines.org_id", "bank_statement_lines.id"],
            name="fk_ralloc2_org_line",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    match_id: str = Field(index=True)
    statement_line_id: str = Field(index=True)
    # payment_item | customer_receipt | bank_fee | internal_transfer
    target_type: str = Field(index=True)
    target_id: str = Field(index=True)
    allocated_paise: int = Field(default=0, sa_column=Column(BigInteger, nullable=False))
    status: str = Field(default="active", index=True)  # active | unmatched | reversed
    created_at: datetime = Field(default_factory=utc_now)


class ReconciliationDecision(SQLModel, table=True):
    __tablename__ = "reconciliation_decisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "match_id"],
            ["reconciliation_matches.org_id", "reconciliation_matches.id"],
            name="fk_rdec_org_match",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    match_id: str = Field(index=True)
    statement_line_id: str | None = Field(default=None, index=True)
    action: str = Field(index=True)  # confirm | reject | unmatch | adjust
    reason: str = Field(default="")
    hindsight_retained: bool = Field(default=False)
    actor_user_id: str = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)


# ---------------------------------------------------------------------------
# ERP-G: Enterprise Hindsight Intelligence, Anomalies & Assistant Audit
# ---------------------------------------------------------------------------


class MemoryEvent(SQLModel, table=True):
    __tablename__ = "memory_events"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_mem_ev_org_id"),
        UniqueConstraint("org_id", "hindsight_document_id", name="uq_mem_ev_org_doc"),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    # procurement | invoice_exception | tax | approval | ap | ar | recon
    module: str = Field(index=True)
    event_type: str = Field(index=True)
    source_entity_type: str = Field(index=True)
    source_entity_id: str = Field(index=True)
    observed_problem: str
    verified_decision: str
    reasoning: str = Field(default="")
    policy_version: str = Field(default="v1")
    tax_rule_version: str | None = Field(default=None)
    hindsight_document_id: str = Field(index=True)
    hindsight_operation_id: str | None = Field(default=None)
    retention_status: str = Field(default="pending", index=True)  # pending | synchronized | failed
    supersession_status: str = Field(default="active", index=True)  # active | superseded
    superseded_by_id: str | None = Field(default=None)
    created_by_user_id: str = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class AnomalyFinding(SQLModel, table=True):
    __tablename__ = "anomaly_findings"
    __table_args__ = (UniqueConstraint("org_id", "id", name="uq_anom_org_id"),)

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    finding_type: str = Field(index=True)
    severity: str = Field(default="medium", index=True)  # low | medium | high
    entity_type: str = Field(index=True)
    entity_id: str = Field(index=True)
    detection_method: str
    explanation: str
    evidence_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    hindsight_context: str = Field(default="")
    status: str = Field(default="open", index=True)  # open | reviewed | dismissed
    reviewed_by_user_id: str | None = Field(default=None, foreign_key="users.id")
    reviewed_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class AssistantQuery(SQLModel, table=True):
    __tablename__ = "assistant_queries"

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    actor_user_id: str = Field(foreign_key="users.id")
    question: str
    answer_markdown: str
    citations_json: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    hindsight_memory_ids: list[str] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    model_used: str = Field(default="deterministic")
    created_at: datetime = Field(default_factory=utc_now)


class RateLimitBucket(SQLModel, table=True):
    __tablename__ = "rate_limit_buckets"

    bucket_key: str = Field(primary_key=True)
    window_started_at: datetime = Field(default_factory=utc_now)
    request_count: int = Field(default=1)
    updated_at: datetime = Field(default_factory=utc_now)


class EmailDelivery(SQLModel, table=True):
    __tablename__ = "email_deliveries"

    id: str = Field(primary_key=True)
    org_id: str = Field(foreign_key="organizations.id", index=True)
    recipient_email: str = Field(index=True)
    template: str = Field(index=True)
    subject: str
    # queued | sent | failed | blocked_unconfigured
    status: str = Field(default="queued", index=True)
    provider_message_id: str | None = Field(default=None)
    attempts: int = Field(default=0)
    last_error: str | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    sent_at: datetime | None = Field(default=None)


class WorkerHeartbeat(SQLModel, table=True):
    __tablename__ = "worker_heartbeats"

    worker_name: str = Field(primary_key=True)
    status: str = Field(default="healthy")
    last_seen_at: datetime = Field(default_factory=utc_now)
    processed_jobs: int = Field(default=0)
    details_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
