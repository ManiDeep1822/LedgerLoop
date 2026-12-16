from __future__ import annotations

import csv
import io
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.core.auth import (
    WRITE_ROLES,
    AuthContext,
    get_tenant_session,
    require_csrf,
    require_roles,
)
from app.core.errors import AppError
from app.core.security import ALL_ROLES
from app.core.tenant import set_tenant_context
from app.models.entities import (
    ARInvoice,
    ARInvoiceLine,
    Customer,
    CustomerCredit,
    CustomerReceipt,
    Receivable,
)
from app.services.receivables import (
    allocate_receipt_to_receivables,
    approve_ar_invoice,
    compute_ar_invoice_tax,
    create_ar_credit_note_or_writeoff,
    create_ar_invoice,
    get_ar_aging,
    recognize_ar_invoice_revenue,
    reconcile_ar_subledger_with_gl,
    record_customer_receipt,
    reverse_customer_receipt,
)

router = APIRouter(tags=["receivables"])
LEAD_ROLES = ("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN")
ADMIN_ROLES = ("CONTROLLER", "FINANCE_ADMIN")


class ARLineIn(BaseModel):
    line_ref: str = "10"
    description: str = Field(min_length=1, max_length=200)
    hsn_sac_code: str = "998314"
    qty: str = "1"
    unit_price_paise: int = Field(ge=0)
    discount_paise: int = Field(default=0, ge=0)
    tax_bps: int = Field(default=0, ge=0, le=5000)


class ARInvoiceIn(BaseModel):
    customer_id: str
    invoice_number: str = Field(min_length=2, max_length=64)
    invoice_date: date
    due_date: date
    items: list[ARLineIn]
    currency: str = "INR"
    hsn_sac_code: str = "998314"
    place_of_supply_state: str = "27"
    note_type: str = "invoice"
    parent_ar_invoice_id: str | None = None
    override_credit_limit: bool = False


class ComputeTaxIn(BaseModel):
    allow_synthetic_demo: bool = False


class RecognizeRevenueIn(BaseModel):
    period_id: str
    transaction_date: date | None = None
    allow_synthetic_demo: bool = False


class ReceiptAllocIn(BaseModel):
    receivable_id: str
    allocated_paise: int = Field(gt=0)


class ReceiptIn(BaseModel):
    customer_id: str
    receipt_number: str = Field(min_length=2, max_length=64)
    receipt_date: date
    amount_paise: int = Field(gt=0)
    period_id: str
    currency: str = "INR"
    payment_method: str = "bank_transfer"
    reference: str = ""
    utr_reference: str = ""
    bank_account_id: str | None = None
    allocations: list[ReceiptAllocIn] = []
    is_advance: bool = False
    idempotency_key: str | None = None


class AllocateReceiptIn(BaseModel):
    period_id: str
    allocation_date: date | None = None
    allocations: list[ReceiptAllocIn]


class ReverseReceiptIn(BaseModel):
    reversal_date: date
    period_id: str
    reason: str = "Receipt returned / bounced"


class CreditNoteIn(BaseModel):
    receivable_id: str
    note_number: str = Field(min_length=2, max_length=64)
    note_type: str = "credit_note"  # credit_note | debit_note | write_off
    amount_paise: int = Field(gt=0)
    tax_paise: int = Field(default=0, ge=0)
    reason: str = Field(min_length=3, max_length=200)
    period_id: str
    txn_date: date


def _ser_inv(inv: ARInvoice, cust_name: str = "") -> dict[str, Any]:
    return {
        "id": inv.id,
        "org_id": inv.org_id,
        "customer_id": inv.customer_id,
        "customer_name": cust_name,
        "invoice_number": inv.invoice_number,
        "note_type": inv.note_type,
        "invoice_date": inv.invoice_date.isoformat(),
        "due_date": inv.due_date.isoformat(),
        "currency": inv.currency,
        "subtotal_paise": inv.subtotal_paise,
        "discount_paise": inv.discount_paise,
        "tax_paise": inv.tax_paise,
        "total_paise": inv.total_paise,
        "hsn_sac_code": inv.hsn_sac_code,
        "place_of_supply_state": inv.place_of_supply_state,
        "tax_statutory_ref": inv.tax_statutory_ref,
        "tax_status": inv.tax_status,
        "approval_status": inv.approval_status,
        "revenue_status": inv.revenue_status,
        "journal_id": inv.journal_id,
        "created_at": inv.created_at.isoformat(),
    }


@router.get("/ar/invoices")
def list_ar_invoices_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    cust_map = {
        c.id: c.legal_name
        for c in session.exec(select(Customer).where(Customer.org_id == auth.org_id)).all()
    }
    invs = list(
        session.exec(
            select(ARInvoice)
            .where(ARInvoice.org_id == auth.org_id)
            .order_by(ARInvoice.created_at.desc())
        ).all()
    )
    return {"items": [_ser_inv(i, cust_map.get(i.customer_id, i.customer_id)) for i in invs]}


@router.post("/ar/invoices", status_code=201)
def create_ar_invoice_route(
    body: ARInvoiceIn,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    if body.override_credit_limit and auth.role not in ADMIN_ROLES:
        raise AppError(
            403, "FORBIDDEN", "Only Controller or Finance Admin can override credit limit."
        )
    inv = create_ar_invoice(
        session,
        org_id=auth.org_id,
        actor_user_id=auth.user_id,
        customer_id=body.customer_id,
        invoice_number=body.invoice_number,
        invoice_date=body.invoice_date,
        due_date=body.due_date,
        items=[ln.model_dump() for ln in body.items],
        currency=body.currency,
        hsn_sac_code=body.hsn_sac_code,
        place_of_supply_state=body.place_of_supply_state,
        note_type=body.note_type,
        parent_ar_invoice_id=body.parent_ar_invoice_id,
        override_credit_limit=body.override_credit_limit,
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(inv)
    return _ser_inv(inv)


@router.get("/ar/invoices/{ar_invoice_id}")
def get_ar_invoice_route(
    ar_invoice_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    inv = session.exec(
        select(ARInvoice).where(ARInvoice.org_id == auth.org_id, ARInvoice.id == ar_invoice_id)
    ).first()
    if inv is None:
        raise AppError(404, "AR_INVOICE_NOT_FOUND", "AR invoice not found.")
    cust = session.exec(
        select(Customer).where(Customer.org_id == auth.org_id, Customer.id == inv.customer_id)
    ).one()
    lines = list(
        session.exec(
            select(ARInvoiceLine).where(
                ARInvoiceLine.org_id == auth.org_id, ARInvoiceLine.ar_invoice_id == inv.id
            )
        ).all()
    )
    rec = session.exec(
        select(Receivable).where(
            Receivable.org_id == auth.org_id, Receivable.ar_invoice_id == inv.id
        )
    ).first()
    return {
        "invoice": _ser_inv(inv, cust.legal_name),
        "lines": [
            {
                "id": ln.id,
                "line_ref": ln.line_ref,
                "description": ln.description,
                "hsn_sac_code": ln.hsn_sac_code,
                "qty": str(ln.qty),
                "unit_price_paise": ln.unit_price_paise,
                "discount_paise": ln.discount_paise,
                "tax_paise": ln.tax_paise,
                "line_total_paise": ln.line_total_paise,
            }
            for ln in lines
        ],
        "receivable": (
            {
                "id": rec.id,
                "outstanding_paise": rec.outstanding_paise,
                "allocated_receipt_paise": rec.allocated_receipt_paise,
                "status": rec.status,
            }
            if rec
            else None
        ),
    }


@router.post("/ar/invoices/{ar_invoice_id}/compute-tax")
def compute_ar_tax_route(
    ar_invoice_id: str,
    body: ComputeTaxIn,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    res = compute_ar_invoice_tax(
        session,
        org_id=auth.org_id,
        ar_invoice_id=ar_invoice_id,
        actor_user_id=auth.user_id,
        allow_synthetic_demo=body.allow_synthetic_demo,
    )
    session.commit()
    return res


@router.post("/ar/invoices/{ar_invoice_id}/approve")
def approve_ar_invoice_route(
    ar_invoice_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    inv = approve_ar_invoice(
        session, org_id=auth.org_id, ar_invoice_id=ar_invoice_id, approver_user_id=auth.user_id
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(inv)
    return _ser_inv(inv)


@router.post("/ar/invoices/{ar_invoice_id}/recognize-revenue")
def recognize_ar_revenue_route(
    ar_invoice_id: str,
    body: RecognizeRevenueIn,
    auth: Annotated[AuthContext, Depends(require_roles(*ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    res = recognize_ar_invoice_revenue(
        session,
        org_id=auth.org_id,
        ar_invoice_id=ar_invoice_id,
        actor_user_id=auth.user_id,
        period_id=body.period_id,
        transaction_date=body.transaction_date,
        allow_synthetic_demo=body.allow_synthetic_demo,
    )
    session.commit()
    return res


@router.get("/ar/receivables")
def list_receivables_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    cust_map = {
        c.id: c.legal_name
        for c in session.exec(select(Customer).where(Customer.org_id == auth.org_id)).all()
    }
    inv_map = {
        i.id: i.invoice_number
        for i in session.exec(select(ARInvoice).where(ARInvoice.org_id == auth.org_id)).all()
    }
    rows = list(
        session.exec(
            select(Receivable)
            .where(Receivable.org_id == auth.org_id)
            .order_by(Receivable.created_at.desc())
        ).all()
    )
    return {
        "items": [
            {
                "id": r.id,
                "customer_id": r.customer_id,
                "customer_name": cust_map.get(r.customer_id, r.customer_id),
                "ar_invoice_id": r.ar_invoice_id,
                "invoice_number": inv_map.get(r.ar_invoice_id, r.ar_invoice_id),
                "currency": r.currency,
                "posted_paise": r.posted_paise,
                "allocated_receipt_paise": r.allocated_receipt_paise,
                "credit_adj_paise": r.credit_adj_paise,
                "debit_adj_paise": r.debit_adj_paise,
                "writeoff_paise": r.writeoff_paise,
                "outstanding_paise": r.outstanding_paise,
                "due_date": r.due_date.isoformat(),
                "status": r.status,
                "journal_id": r.journal_id,
            }
            for r in rows
        ]
    }


@router.get("/ar/receipts")
def list_receipts_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    cust_map = {
        c.id: c.legal_name
        for c in session.exec(select(Customer).where(Customer.org_id == auth.org_id)).all()
    }
    rcpts = list(
        session.exec(
            select(CustomerReceipt)
            .where(CustomerReceipt.org_id == auth.org_id)
            .order_by(CustomerReceipt.created_at.desc())
        ).all()
    )
    credits = list(
        session.exec(select(CustomerCredit).where(CustomerCredit.org_id == auth.org_id)).all()
    )
    return {
        "items": [
            {
                "id": r.id,
                "customer_id": r.customer_id,
                "customer_name": cust_map.get(r.customer_id, r.customer_id),
                "receipt_number": r.receipt_number,
                "receipt_date": r.receipt_date.isoformat(),
                "currency": r.currency,
                "amount_paise": r.amount_paise,
                "allocated_paise": r.allocated_paise,
                "unallocated_paise": r.unallocated_paise,
                "utr_reference": r.utr_reference,
                "reference": r.reference,
                "is_advance": r.is_advance,
                "status": r.status,
                "journal_id": r.journal_id,
            }
            for r in rcpts
        ],
        "unapplied_credits_paise": sum(
            c.remaining_paise for c in credits if c.status == "available"
        ),
    }


@router.post("/ar/receipts", status_code=201)
def create_receipt_route(
    body: ReceiptIn,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    rcpt = record_customer_receipt(
        session,
        org_id=auth.org_id,
        actor_user_id=auth.user_id,
        customer_id=body.customer_id,
        receipt_number=body.receipt_number,
        receipt_date=body.receipt_date,
        amount_paise=body.amount_paise,
        period_id=body.period_id,
        currency=body.currency,
        payment_method=body.payment_method,
        reference=body.reference,
        utr_reference=body.utr_reference,
        bank_account_id=body.bank_account_id,
        allocations=[a.model_dump() for a in body.allocations],
        is_advance=body.is_advance,
        idempotency_key=body.idempotency_key,
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(rcpt)
    return {
        "id": rcpt.id,
        "receipt_number": rcpt.receipt_number,
        "amount_paise": rcpt.amount_paise,
        "allocated_paise": rcpt.allocated_paise,
        "unallocated_paise": rcpt.unallocated_paise,
        "journal_id": rcpt.journal_id,
        "status": rcpt.status,
    }


@router.post("/ar/receipts/{receipt_id}/allocate")
def allocate_receipt_route(
    receipt_id: str,
    body: AllocateReceiptIn,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    rcpt = allocate_receipt_to_receivables(
        session,
        org_id=auth.org_id,
        receipt_id=receipt_id,
        actor_user_id=auth.user_id,
        allocations=[a.model_dump() for a in body.allocations],
        period_id=body.period_id,
        allocation_date=body.allocation_date,
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(rcpt)
    return {
        "id": rcpt.id,
        "allocated_paise": rcpt.allocated_paise,
        "unallocated_paise": rcpt.unallocated_paise,
    }


@router.post("/ar/receipts/{receipt_id}/reverse")
def reverse_receipt_route(
    receipt_id: str,
    body: ReverseReceiptIn,
    auth: Annotated[AuthContext, Depends(require_roles(*ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    rcpt = reverse_customer_receipt(
        session,
        org_id=auth.org_id,
        receipt_id=receipt_id,
        actor_user_id=auth.user_id,
        reversal_date=body.reversal_date,
        period_id=body.period_id,
        reason=body.reason,
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(rcpt)
    return {
        "id": rcpt.id,
        "status": rcpt.status,
        "reversal_journal_id": rcpt.reversal_journal_id,
    }


@router.post("/ar/credit-notes", status_code=201)
def create_ar_credit_note_route(
    body: CreditNoteIn,
    auth: Annotated[AuthContext, Depends(require_roles(*ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    cn = create_ar_credit_note_or_writeoff(
        session,
        org_id=auth.org_id,
        actor_user_id=auth.user_id,
        **body.model_dump(),
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(cn)
    return {
        "id": cn.id,
        "note_number": cn.note_number,
        "note_type": cn.note_type,
        "total_paise": cn.total_paise,
        "journal_id": cn.journal_id,
        "status": cn.status,
    }


@router.get("/ar/aging")
def ar_aging_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    return get_ar_aging(session, org_id=auth.org_id)


@router.get("/reports/accounts-receivable")
def ar_report_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    format: str = "json",
) -> Any:
    aging = get_ar_aging(session, org_id=auth.org_id)
    recon = reconcile_ar_subledger_with_gl(session, org_id=auth.org_id)
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Receivable ID", "Customer", "Due Date", "Bucket", "Outstanding Paise"])
        for it in aging["items"]:
            w.writerow(
                [
                    it["receivable_id"],
                    it["customer_name"],
                    it["due_date"],
                    it["bucket"],
                    it["outstanding_paise"],
                ]
            )
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="ar-aging-report.csv"'},
        )
    return {"aging": aging, "gl_reconciliation": recon}


@router.get("/reports/ar-gl-reconciliation")
def ar_gl_recon_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    return reconcile_ar_subledger_with_gl(session, org_id=auth.org_id)
