from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.core.auth import (
    AuthContext,
    get_current_auth,
    get_tenant_session,
    require_csrf,
    require_roles,
)
from app.core.errors import AppError
from app.core.tenant import set_tenant_context
from app.models.entities import Invoice, Payable, PayableAdjustment, PaymentAllocation, Vendor
from app.services.payables import (
    apply_payable_adjustment,
    get_ap_aging,
    get_vendor_statement,
    post_approved_invoice_to_gl,
    reconcile_ap_subledger_with_gl,
)

router = APIRouter(tags=["payables"])
POSTING_ROLES = ("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN")
ADMIN_ROLES = ("CONTROLLER", "FINANCE_ADMIN")


class PostInvoiceIn(BaseModel):
    period_id: str
    transaction_date: date
    allow_synthetic_demo: bool = False


class AdjustmentIn(BaseModel):
    adjustment_type: str
    amount_paise: int = Field(gt=0)
    period_id: str
    transaction_date: date
    reason: str = Field(min_length=3, max_length=300)


@router.get("/payables")
def list_payables(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    status: str | None = None,
) -> dict[str, Any]:
    stmt = (
        select(Payable, Invoice, Vendor)
        .join(Invoice, (Invoice.id == Payable.invoice_id) & (Invoice.org_id == Payable.org_id))
        .join(Vendor, (Vendor.id == Payable.vendor_id) & (Vendor.org_id == Payable.org_id))
        .where(Payable.org_id == auth.org_id)
        .order_by(Payable.due_date)
    )
    if status:
        stmt = stmt.where(Payable.status == status)
    rows = session.exec(stmt).all()
    return {
        "items": [
            {
                "id": p.id,
                "invoice_id": inv.id,
                "invoice_number": inv.invoice_number,
                "vendor_id": v.id,
                "vendor_name": v.name,
                "currency": p.currency,
                "posted_liability_paise": p.posted_liability_paise,
                "tax_withheld_paise": p.tax_withheld_paise,
                "reserved_paise": p.reserved_paise,
                "settled_paise": p.settled_paise,
                "outstanding_paise": p.outstanding_paise,
                "due_date": p.due_date.isoformat(),
                "status": p.status,
                "posted_journal_id": p.posted_journal_id,
            }
            for p, inv, v in rows
        ]
    }


@router.get("/payables/aging")
def ap_aging_route(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    as_of: date | None = None,
) -> dict[str, Any]:
    return get_ap_aging(session, org_id=auth.org_id, as_of=as_of)


@router.get("/payables/{payable_id}")
def get_payable_detail(
    payable_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    p = session.exec(
        select(Payable).where(Payable.org_id == auth.org_id, Payable.id == payable_id)
    ).first()
    if p is None:
        raise AppError(404, "PAYABLE_NOT_FOUND", "Payable not found.")
    inv = session.exec(
        select(Invoice).where(Invoice.org_id == auth.org_id, Invoice.id == p.invoice_id)
    ).one()
    v = session.exec(
        select(Vendor).where(Vendor.org_id == auth.org_id, Vendor.id == p.vendor_id)
    ).one()
    adjs = list(
        session.exec(
            select(PayableAdjustment).where(
                PayableAdjustment.org_id == auth.org_id,
                PayableAdjustment.payable_id == p.id,
            )
        ).all()
    )
    allocs = list(
        session.exec(
            select(PaymentAllocation).where(
                PaymentAllocation.org_id == auth.org_id,
                PaymentAllocation.payable_id == p.id,
            )
        ).all()
    )
    return {
        "payable": {
            "id": p.id,
            "invoice_id": p.invoice_id,
            "invoice_number": inv.invoice_number,
            "vendor_id": p.vendor_id,
            "vendor_name": v.name,
            "currency": p.currency,
            "original_amount_paise": p.original_amount_paise,
            "approved_amount_paise": p.approved_amount_paise,
            "posted_liability_paise": p.posted_liability_paise,
            "tax_withheld_paise": p.tax_withheld_paise,
            "adjustment_net_paise": p.adjustment_net_paise,
            "reserved_paise": p.reserved_paise,
            "settled_paise": p.settled_paise,
            "outstanding_paise": p.outstanding_paise,
            "due_date": p.due_date.isoformat(),
            "posted_journal_id": p.posted_journal_id,
            "status": p.status,
        },
        "adjustments": [
            {
                "id": a.id,
                "adjustment_type": a.adjustment_type,
                "amount_paise": a.amount_paise,
                "journal_id": a.journal_id,
                "reason": a.reason,
                "created_at": a.created_at.isoformat(),
            }
            for a in adjs
        ],
        "allocations": [
            {
                "id": al.id,
                "payment_item_id": al.payment_item_id,
                "amount_paise": al.amount_paise,
                "status": al.status,
                "created_at": al.created_at.isoformat(),
            }
            for al in allocs
        ],
    }


@router.get("/vendors/{vendor_id}/statement")
def vendor_statement_route(
    vendor_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    return get_vendor_statement(session, org_id=auth.org_id, vendor_id=vendor_id)


@router.post("/invoices/{invoice_id}/post-to-gl")
def post_invoice_to_gl_route(
    invoice_id: str,
    body: PostInvoiceIn,
    auth: Annotated[AuthContext, Depends(require_roles(*POSTING_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    payable, journal_id = post_approved_invoice_to_gl(
        session,
        org_id=auth.org_id,
        invoice_id=invoice_id,
        actor_user_id=auth.user_id,
        period_id=body.period_id,
        transaction_date=body.transaction_date,
        allow_synthetic_demo=body.allow_synthetic_demo,
    )
    pid = payable.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(Payable).where(Payable.org_id == auth.org_id, Payable.id == pid)
    ).one()
    return {
        "payable_id": fresh.id,
        "journal_id": journal_id,
        "outstanding_paise": fresh.outstanding_paise,
        "status": fresh.status,
    }


@router.post("/payables/{payable_id}/adjustments")
def create_payable_adjustment_route(
    payable_id: str,
    body: AdjustmentIn,
    auth: Annotated[AuthContext, Depends(require_roles(*ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    adj = apply_payable_adjustment(
        session,
        org_id=auth.org_id,
        payable_id=payable_id,
        actor_user_id=auth.user_id,
        adjustment_type=body.adjustment_type,
        amount_paise=body.amount_paise,
        period_id=body.period_id,
        transaction_date=body.transaction_date,
        reason=body.reason,
    )
    aid = adj.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(PayableAdjustment).where(
            PayableAdjustment.org_id == auth.org_id, PayableAdjustment.id == aid
        )
    ).one()
    return {"id": fresh.id, "journal_id": fresh.journal_id, "amount_paise": fresh.amount_paise}


@router.get("/reports/accounts-payable")
def ap_report_route(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    recon = reconcile_ap_subledger_with_gl(session, org_id=auth.org_id)
    aging = get_ap_aging(session, org_id=auth.org_id)
    return {
        "reconciliation": recon,
        "aging": aging,
    }
