from datetime import UTC, datetime

from sqlalchemy import JSON, Column, Index
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(UTC)


class Vendor(SQLModel, table=True):
    __tablename__ = "vendors"

    id: str = Field(primary_key=True)
    name: str = Field(index=True)
    registration_status: str = Field(default="registered")  # registered | unregistered
    written_terms: str = Field(default="Net 30")
    active: bool = Field(default=True)


class PurchaseOrder(SQLModel, table=True):
    __tablename__ = "purchase_orders"

    id: str = Field(primary_key=True)
    vendor_id: str = Field(foreign_key="vendors.id", index=True)
    currency: str = Field(default="INR")
    total_paise: int
    created_at: datetime = Field(default_factory=utc_now)


class POItem(SQLModel, table=True):
    __tablename__ = "po_items"

    id: str = Field(primary_key=True)
    po_id: str = Field(foreign_key="purchase_orders.id", index=True)
    line_ref: str
    description: str
    ordered_qty: int
    unit_price_paise: int


class GoodsReceiptNote(SQLModel, table=True):
    __tablename__ = "goods_receipt_notes"

    id: str = Field(primary_key=True)
    po_id: str = Field(foreign_key="purchase_orders.id", index=True)
    accepted_date: datetime


class GRNItem(SQLModel, table=True):
    __tablename__ = "grn_items"

    id: str = Field(primary_key=True)
    grn_id: str = Field(foreign_key="goods_receipt_notes.id", index=True)
    line_ref: str
    received_qty: int


class Invoice(SQLModel, table=True):
    __tablename__ = "invoices"

    id: str = Field(primary_key=True)
    vendor_id: str = Field(foreign_key="vendors.id", index=True)
    po_id: str | None = Field(default=None, foreign_key="purchase_orders.id", index=True)
    invoice_number: str
    normalized_invoice_number: str = Field(index=True)
    invoice_date: datetime
    due_date: datetime
    subtotal_paise: int
    tax_paise: int
    total_paise: int


class InvoiceItem(SQLModel, table=True):
    __tablename__ = "invoice_items"

    id: str = Field(primary_key=True)
    invoice_id: str = Field(foreign_key="invoices.id", index=True)
    line_ref: str
    description: str
    qty: int
    unit_price_paise: int
    extra_charge_paise: int = Field(default=0)
    tax_paise: int = Field(default=0)


class Policy(SQLModel, table=True):
    __tablename__ = "policies"

    id: str = Field(primary_key=True)
    version: str = Field(index=True, unique=True)
    effective_from: datetime
    is_current: bool = Field(default=True, index=True)
    rate_tolerance_bps: int = Field(default=100)  # 100 bps = 1.00%
    extra_charge_limit_paise: int = Field(default=100000)  # Rs 1,000
    require_grn: bool = Field(default=True)
    deadline_warning_days: int = Field(default=3)


class Reviewer(SQLModel, table=True):
    __tablename__ = "reviewers"

    id: str = Field(primary_key=True)
    name: str
    role: str
    approval_limit_paise: int
    active: bool = Field(default=True)


class ExceptionCase(SQLModel, table=True):
    __tablename__ = "exception_cases"
    __table_args__ = (
        Index("ix_exception_status_type", "status", "primary_type"),
        Index("ix_exception_created_at", "created_at"),
    )

    id: str = Field(primary_key=True)
    invoice_id: str = Field(foreign_key="invoices.id", unique=True, index=True)
    vendor_id: str = Field(foreign_key="vendors.id", index=True)
    primary_type: str = Field(index=True)
    findings_json: list[dict] = Field(default_factory=list, sa_column=Column(JSON))
    severity: str = Field(default="medium", index=True)  # low | medium | high
    status: str = Field(
        default="open", index=True
    )  # open | under_review | awaiting_information | escalated | resolved
    is_historical_seed: bool = Field(default=False, index=True)
    version: int = Field(default=1)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class Proposal(SQLModel, table=True):
    __tablename__ = "proposals"

    id: str = Field(primary_key=True)
    case_id: str = Field(foreign_key="exception_cases.id", index=True)
    model: str
    memory_mode: str  # on | off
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

    id: str = Field(primary_key=True)
    case_id: str = Field(foreign_key="exception_cases.id", index=True)
    proposal_id: str | None = Field(default=None, foreign_key="proposals.id")
    reviewer_id: str = Field(foreign_key="reviewers.id")
    policy_version: str
    action: str
    reason: str
    verified_outcome: str | None = Field(default=None)
    idempotency_key: str = Field(unique=True, index=True)
    created_at: datetime = Field(default_factory=utc_now)


class MemoryOperation(SQLModel, table=True):
    __tablename__ = "memory_operations"

    id: str = Field(primary_key=True)
    decision_id: str = Field(foreign_key="decisions.id", index=True)
    case_id: str = Field(foreign_key="exception_cases.id", index=True)
    bank_id: str
    document_id: str
    status: str = Field(
        default="pending", index=True
    )  # pending | processing | synchronized | failed | superseded
    provider_operation_id: str | None = Field(default=None)
    retry_count: int = Field(default=0)
    last_error: str | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class AuditEvent(SQLModel, table=True):
    __tablename__ = "audit_events"

    id: str = Field(primary_key=True)
    case_id: str = Field(foreign_key="exception_cases.id", index=True)
    event_type: str = Field(index=True)
    actor: str
    payload_json: dict = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utc_now, index=True)


class EvaluationRun(SQLModel, table=True):
    __tablename__ = "evaluation_runs"

    id: str = Field(primary_key=True)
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
