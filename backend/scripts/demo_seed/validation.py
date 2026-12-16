from __future__ import annotations

from sqlalchemy import func
from sqlmodel import Session, select

from app.core.config import Settings
from app.core.tenant import set_tenant_context
from app.integrations.storage import S3StorageAdapter
from app.models.entities import (
    Account,
    ApprovalDecision,
    ARInvoice,
    BankAccount,
    BankStatementLine,
    Customer,
    CustomerReceipt,
    Document,
    ExceptionCase,
    GoodsReceiptNote,
    Invoice,
    Journal,
    JournalLine,
    MemoryEvent,
    Payable,
    PaymentAllocation,
    PaymentBatch,
    PurchaseOrder,
    Receivable,
    ReconciliationMatch,
    Vendor,
)
from app.services.integrity import run_integrity_checks


def validate_demo_organization(
    session: Session,
    *,
    settings: Settings,
    org_id: str,
    secondary_org_id: str,
) -> dict[str, object]:
    """Execute end-to-end SQL, accounting, AP/AR, BS/CF, MinIO, and RLS validation."""
    set_tenant_context(session, org_id)

    counts = {
        "vendors": session.exec(select(func.count(Vendor.id)).where(Vendor.org_id == org_id)).one(),
        "customers": session.exec(
            select(func.count(Customer.id)).where(Customer.org_id == org_id)
        ).one(),
        "accounts": session.exec(
            select(func.count(Account.id)).where(Account.org_id == org_id)
        ).one(),
        "purchase_orders": session.exec(
            select(func.count(PurchaseOrder.id)).where(PurchaseOrder.org_id == org_id)
        ).one(),
        "goods_receipt_notes": session.exec(
            select(func.count(GoodsReceiptNote.id)).where(GoodsReceiptNote.org_id == org_id)
        ).one(),
        "supplier_invoices": session.exec(
            select(func.count(Invoice.id)).where(Invoice.org_id == org_id)
        ).one(),
        "documents": session.exec(
            select(func.count(Document.id)).where(Document.org_id == org_id)
        ).one(),
        "exception_cases": session.exec(
            select(func.count(ExceptionCase.id)).where(ExceptionCase.org_id == org_id)
        ).one(),
        "approval_decisions": session.exec(
            select(func.count(ApprovalDecision.id)).where(ApprovalDecision.org_id == org_id)
        ).one(),
        "payables": session.exec(
            select(func.count(Payable.id)).where(Payable.org_id == org_id)
        ).one(),
        "payment_batches": session.exec(
            select(func.count(PaymentBatch.id)).where(PaymentBatch.org_id == org_id)
        ).one(),
        "payment_allocations": session.exec(
            select(func.count(PaymentAllocation.id)).where(PaymentAllocation.org_id == org_id)
        ).one(),
        "ar_invoices": session.exec(
            select(func.count(ARInvoice.id)).where(ARInvoice.org_id == org_id)
        ).one(),
        "receivables": session.exec(
            select(func.count(Receivable.id)).where(Receivable.org_id == org_id)
        ).one(),
        "customer_receipts": session.exec(
            select(func.count(CustomerReceipt.id)).where(CustomerReceipt.org_id == org_id)
        ).one(),
        "bank_accounts": session.exec(
            select(func.count(BankAccount.id)).where(BankAccount.org_id == org_id)
        ).one(),
        "bank_statement_lines": session.exec(
            select(func.count(BankStatementLine.id)).where(BankStatementLine.org_id == org_id)
        ).one(),
        "reconciliation_matches": session.exec(
            select(func.count(ReconciliationMatch.id)).where(ReconciliationMatch.org_id == org_id)
        ).one(),
        "journals": session.exec(
            select(func.count(Journal.id)).where(Journal.org_id == org_id)
        ).one(),
        "journal_lines": session.exec(
            select(func.count(JournalLine.id)).where(JournalLine.org_id == org_id)
        ).one(),
        "memory_events": session.exec(
            select(func.count(MemoryEvent.id)).where(MemoryEvent.org_id == org_id)
        ).one(),
    }

    integrity = run_integrity_checks(session, org_id=org_id)

    # Verify MinIO sample object readability
    sample_doc = session.exec(select(Document).where(Document.org_id == org_id).limit(1)).first()
    minio_ok = False
    if sample_doc is not None:
        storage = S3StorageAdapter(settings)
        raw = storage.get_bytes(key=sample_doc.storage_key)
        minio_ok = len(raw) == sample_doc.size_bytes

    # Verify cross-tenant RLS isolation against secondary org
    set_tenant_context(session, secondary_org_id)
    leaked_vendors = session.exec(
        select(func.count(Vendor.id)).where(Vendor.org_id == org_id)
    ).one()
    set_tenant_context(session, org_id)

    total_records = sum(int(v) for v in counts.values())
    passed = bool(integrity["all_passed"]) and minio_ok and int(leaked_vendors) == 0

    return {
        "org_id": org_id,
        "passed": passed,
        "total_core_records": total_records,
        "counts": {k: int(v) for k, v in counts.items()},
        "integrity": integrity,
        "minio_sample_verified": minio_ok,
        "cross_tenant_leaks": int(leaked_vendors),
    }
