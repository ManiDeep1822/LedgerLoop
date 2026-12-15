from datetime import UTC, datetime

from sqlalchemy import JSON, Column, ForeignKeyConstraint, Index, UniqueConstraint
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
    __table_args__ = (UniqueConstraint("org_id", "id", name="uq_vendors_org_id"),)

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    name: str = Field(index=True)
    registration_status: str = Field(default="registered")
    written_terms: str = Field(default="Net 30")
    active: bool = Field(default=True)


class PurchaseOrder(SQLModel, table=True):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_po_org_id"),
        ForeignKeyConstraint(
            ["org_id", "vendor_id"],
            ["vendors.org_id", "vendors.id"],
            name="fk_po_org_vendor",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    vendor_id: str = Field(index=True)
    currency: str = Field(default="INR")
    total_paise: int
    created_at: datetime = Field(default_factory=utc_now)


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
    ordered_qty: int
    unit_price_paise: int


class GoodsReceiptNote(SQLModel, table=True):
    __tablename__ = "goods_receipt_notes"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_grn_org_id"),
        ForeignKeyConstraint(
            ["org_id", "po_id"],
            ["purchase_orders.org_id", "purchase_orders.id"],
            name="fk_grn_org_po",
        ),
    )

    id: str = Field(primary_key=True)
    org_id: str = Field(default="org-demo-acme", foreign_key="organizations.id", index=True)
    po_id: str = Field(index=True)
    accepted_date: datetime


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
    subtotal_paise: int
    tax_paise: int
    total_paise: int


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
    case_id: str = Field(index=True)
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
