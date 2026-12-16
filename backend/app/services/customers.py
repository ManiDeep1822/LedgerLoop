from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import encrypt_mfa_secret
from app.models.entities import (
    ARCreditNote,
    ARInvoice,
    AuditEvent,
    Customer,
    CustomerCredit,
    CustomerReceipt,
    Receivable,
)
from app.services.tax import validate_gstin, validate_pan


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _mask_pan(pan: str | None) -> str | None:
    if not pan:
        return None
    p = pan.strip().upper()
    if len(p) < 6:
        return "****"
    return f"{p[:2]}****{p[-2:]}"


def _audit(
    session: Session,
    org_id: str,
    actor_user_id: str,
    event_type: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any],
) -> None:
    session.add(
        AuditEvent(
            id=f"AUD-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            actor=actor_user_id,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            payload_json=payload,
        )
    )


def serialize_customer(c: Customer) -> dict[str, Any]:
    return {
        "id": c.id,
        "org_id": c.org_id,
        "customer_code": c.customer_code,
        "legal_name": c.legal_name,
        "trading_name": c.trading_name,
        "gstin": c.gstin,
        "pan_masked": c.pan_masked,
        "contact_name": c.contact_name,
        "contact_email": c.contact_email,
        "contact_phone": c.contact_phone,
        "billing_address": c.billing_address,
        "shipping_address": c.shipping_address,
        "payment_terms_days": c.payment_terms_days,
        "credit_limit_paise": c.credit_limit_paise,
        "currency": c.currency,
        "status": c.status,
        "archived_at": c.archived_at.isoformat() if c.archived_at else None,
        "created_at": c.created_at.isoformat(),
    }


def create_customer(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    customer_code: str,
    legal_name: str,
    trading_name: str = "",
    gstin: str | None = None,
    pan: str | None = None,
    contact_name: str = "",
    contact_email: str = "",
    contact_phone: str = "",
    billing_address: str = "",
    shipping_address: str = "",
    payment_terms_days: int = 30,
    credit_limit_paise: int = 0,
    currency: str = "INR",
) -> Customer:
    code = customer_code.strip().upper()
    if not code:
        raise AppError(422, "INVALID_CUSTOMER_CODE", "Customer code is required.")
    dup = session.exec(
        select(Customer).where(Customer.org_id == org_id, Customer.customer_code == code)
    ).first()
    if dup is not None:
        raise AppError(409, "DUPLICATE_CUSTOMER_CODE", f"Customer code {code} already exists.")

    clean_gstin = gstin.strip().upper() if gstin else None
    if clean_gstin and not validate_gstin(clean_gstin):
        raise AppError(422, "INVALID_GSTIN", "Invalid GSTIN format or checksum.")

    clean_pan = pan.strip().upper() if pan else None
    if clean_pan and not validate_pan(clean_pan):
        raise AppError(422, "INVALID_PAN", "Invalid PAN format.")
    if credit_limit_paise < 0:
        raise AppError(422, "INVALID_CREDIT_LIMIT", "Credit limit cannot be negative.")

    pan_enc = encrypt_mfa_secret(clean_pan, get_settings()) if clean_pan else None
    cust = Customer(
        id=f"CUST-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        customer_code=code,
        legal_name=legal_name.strip(),
        trading_name=trading_name.strip() or legal_name.strip(),
        gstin=clean_gstin,
        pan_encrypted=pan_enc,
        pan_masked=_mask_pan(clean_pan),
        contact_name=contact_name.strip(),
        contact_email=contact_email.strip(),
        contact_phone=contact_phone.strip(),
        billing_address=billing_address.strip(),
        shipping_address=shipping_address.strip() or billing_address.strip(),
        payment_terms_days=payment_terms_days,
        credit_limit_paise=credit_limit_paise,
        currency=currency.strip().upper() or "INR",
        status="active",
    )
    session.add(cust)
    _audit(
        session,
        org_id,
        actor_user_id,
        "customer_created",
        "customer",
        cust.id,
        {"customer_code": cust.customer_code, "legal_name": cust.legal_name},
    )
    session.flush()
    return cust


def update_customer(
    session: Session,
    *,
    org_id: str,
    customer_id: str,
    actor_user_id: str,
    updates: dict[str, Any],
) -> Customer:
    cust = session.exec(
        select(Customer).where(Customer.org_id == org_id, Customer.id == customer_id)
    ).first()
    if cust is None:
        raise AppError(404, "CUSTOMER_NOT_FOUND", "Customer not found.")
    if "gstin" in updates and updates["gstin"]:
        g = str(updates["gstin"]).strip().upper()
        if not validate_gstin(g):
            raise AppError(422, "INVALID_GSTIN", "Invalid GSTIN format or checksum.")
        cust.gstin = g
    if "pan" in updates and updates["pan"]:
        p = str(updates["pan"]).strip().upper()
        if not validate_pan(p):
            raise AppError(422, "INVALID_PAN", "Invalid PAN format.")
        cust.pan_encrypted = encrypt_mfa_secret(p, get_settings())
        cust.pan_masked = _mask_pan(p)
    for field in (
        "legal_name",
        "trading_name",
        "contact_name",
        "contact_email",
        "contact_phone",
        "billing_address",
        "shipping_address",
        "payment_terms_days",
        "credit_limit_paise",
        "currency",
    ):
        if field in updates and updates[field] is not None:
            setattr(cust, field, updates[field])
    if cust.credit_limit_paise < 0:
        raise AppError(422, "INVALID_CREDIT_LIMIT", "Credit limit cannot be negative.")
    cust.updated_at = _utc_now()
    session.add(cust)
    _audit(
        session,
        org_id,
        actor_user_id,
        "customer_updated",
        "customer",
        cust.id,
        {"fields": sorted(updates.keys())},
    )
    session.flush()
    return cust


def archive_customer(
    session: Session,
    *,
    org_id: str,
    customer_id: str,
    actor_user_id: str,
) -> Customer:
    cust = session.exec(
        select(Customer).where(Customer.org_id == org_id, Customer.id == customer_id)
    ).first()
    if cust is None:
        raise AppError(404, "CUSTOMER_NOT_FOUND", "Customer not found.")
    open_rec = session.exec(
        select(Receivable).where(
            Receivable.org_id == org_id,
            Receivable.customer_id == customer_id,
            Receivable.outstanding_paise > 0,
        )
    ).first()
    if open_rec is not None:
        raise AppError(
            409,
            "CUSTOMER_HAS_OPEN_RECEIVABLES",
            "Cannot archive customer with open receivable balances.",
        )
    cust.status = "archived"
    cust.archived_at = _utc_now()
    cust.updated_at = _utc_now()
    session.add(cust)
    _audit(
        session,
        org_id,
        actor_user_id,
        "customer_archived",
        "customer",
        cust.id,
        {"customer_code": cust.customer_code},
    )
    session.flush()
    return cust


def get_customer_statement(
    session: Session,
    *,
    org_id: str,
    customer_id: str,
) -> dict[str, Any]:
    cust = session.exec(
        select(Customer).where(Customer.org_id == org_id, Customer.id == customer_id)
    ).first()
    if cust is None:
        raise AppError(404, "CUSTOMER_NOT_FOUND", "Customer not found.")

    receivables = list(
        session.exec(
            select(Receivable)
            .where(Receivable.org_id == org_id, Receivable.customer_id == customer_id)
            .order_by(Receivable.created_at.asc())
        ).all()
    )
    receipts = list(
        session.exec(
            select(CustomerReceipt)
            .where(CustomerReceipt.org_id == org_id, CustomerReceipt.customer_id == customer_id)
            .order_by(CustomerReceipt.receipt_date.asc())
        ).all()
    )
    notes = list(
        session.exec(
            select(ARCreditNote)
            .where(ARCreditNote.org_id == org_id, ARCreditNote.customer_id == customer_id)
            .order_by(ARCreditNote.created_at.asc())
        ).all()
    )
    credits = list(
        session.exec(
            select(CustomerCredit).where(
                CustomerCredit.org_id == org_id,
                CustomerCredit.customer_id == customer_id,
                CustomerCredit.status == "available",
            )
        ).all()
    )
    inv_map = {
        inv.id: inv.invoice_number
        for inv in session.exec(
            select(ARInvoice).where(
                ARInvoice.org_id == org_id, ARInvoice.customer_id == customer_id
            )
        ).all()
    }

    total_invoiced = sum(r.posted_paise for r in receivables)
    total_outstanding = sum(r.outstanding_paise for r in receivables)
    total_unapplied_credit = sum(c.remaining_paise for c in credits)
    utilization_pct = (
        round((total_outstanding / cust.credit_limit_paise) * 100, 2)
        if cust.credit_limit_paise > 0
        else 0.0
    )

    return {
        "customer": serialize_customer(cust),
        "summary": {
            "total_invoiced_paise": total_invoiced,
            "total_outstanding_paise": total_outstanding,
            "total_unapplied_credit_paise": total_unapplied_credit,
            "credit_limit_paise": cust.credit_limit_paise,
            "credit_utilization_pct": utilization_pct,
        },
        "receivables": [
            {
                "id": r.id,
                "ar_invoice_id": r.ar_invoice_id,
                "invoice_number": inv_map.get(r.ar_invoice_id, r.ar_invoice_id),
                "posted_paise": r.posted_paise,
                "allocated_receipt_paise": r.allocated_receipt_paise,
                "credit_adj_paise": r.credit_adj_paise,
                "debit_adj_paise": r.debit_adj_paise,
                "writeoff_paise": r.writeoff_paise,
                "outstanding_paise": r.outstanding_paise,
                "due_date": r.due_date.isoformat(),
                "status": r.status,
            }
            for r in receivables
        ],
        "receipts": [
            {
                "id": rc.id,
                "receipt_number": rc.receipt_number,
                "receipt_date": rc.receipt_date.isoformat(),
                "amount_paise": rc.amount_paise,
                "allocated_paise": rc.allocated_paise,
                "unallocated_paise": rc.unallocated_paise,
                "utr_reference": rc.utr_reference,
                "status": rc.status,
            }
            for rc in receipts
        ],
        "credit_notes": [
            {
                "id": n.id,
                "note_number": n.note_number,
                "note_type": n.note_type,
                "total_paise": n.total_paise,
                "reason": n.reason,
                "status": n.status,
            }
            for n in notes
        ],
    }
