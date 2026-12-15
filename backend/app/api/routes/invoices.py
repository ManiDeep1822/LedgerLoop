import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.core.auth import (
    WRITE_ROLES,
    AuthContext,
    get_current_auth,
    get_tenant_session,
    require_csrf,
    require_roles,
)
from app.core.errors import AppError
from app.core.tenant import set_tenant_context
from app.models.entities import (
    AuditEvent,
    ExceptionCase,
    GoodsReceiptNote,
    GRNItem,
    Invoice,
    InvoiceItem,
    POItem,
    Policy,
    PurchaseOrder,
    Vendor,
)
from app.services.matcher import match_invoice_three_way, normalize_invoice_number

router = APIRouter(prefix="/invoices", tags=["invoices"])


class InvoiceItemInput(BaseModel):
    line_ref: str = Field(min_length=1, max_length=24)
    description: str = Field(default="Invoice line item", max_length=200)
    qty: int = Field(gt=0)
    unit_price_paise: int = Field(gt=0)
    extra_charge_paise: int = Field(default=0, ge=0)
    tax_paise: int = Field(default=0, ge=0)


class InvoiceCreateRequest(BaseModel):
    vendor_id: str
    po_id: str | None = None
    invoice_number: str = Field(min_length=1, max_length=60)
    invoice_date: datetime
    due_date: datetime
    currency: str = Field(default="INR", max_length=8)
    discount_paise: int = Field(default=0, ge=0)
    note_type: str = Field(default="standard", pattern="^(standard|credit_note|debit_note)$")
    revision_of_invoice_id: str | None = None
    items: list[InvoiceItemInput] = Field(min_length=1)


def run_invoice_match(
    session: Session,
    org_id: str,
    invoice: Invoice,
    actor_name: str,
) -> dict:
    """Run deterministic 3-way matching and create/update an ExceptionCase if findings exist."""
    policy = session.exec(select(Policy).where(Policy.org_id == org_id, Policy.is_current)).first()
    if policy is None:
        raise AppError(500, "MISSING_POLICY", "No active policy found for organization.")

    inv_items = session.exec(
        select(InvoiceItem).where(
            InvoiceItem.invoice_id == invoice.id, InvoiceItem.org_id == org_id
        )
    ).all()
    po = (
        session.exec(
            select(PurchaseOrder).where(
                PurchaseOrder.id == invoice.po_id, PurchaseOrder.org_id == org_id
            )
        ).first()
        if invoice.po_id
        else None
    )
    po_items = (
        session.exec(select(POItem).where(POItem.po_id == po.id, POItem.org_id == org_id)).all()
        if po
        else []
    )
    grns = (
        session.exec(
            select(GoodsReceiptNote).where(
                GoodsReceiptNote.po_id == po.id, GoodsReceiptNote.org_id == org_id
            )
        ).all()
        if po
        else []
    )
    grn_ids = {g.id for g in grns}
    grn_items = (
        [
            gi
            for gi in session.exec(select(GRNItem).where(GRNItem.org_id == org_id)).all()
            if gi.grn_id in grn_ids
        ]
        if grn_ids
        else []
    )

    # Exclude parent invoice when legitimate revision or credit/debit note
    all_vendor_invs = session.exec(
        select(Invoice).where(
            Invoice.org_id == org_id,
            Invoice.vendor_id == invoice.vendor_id,
            Invoice.id != invoice.id,
        )
    ).all()
    siblings = [
        sib
        for sib in all_vendor_invs
        if sib.id != invoice.revision_of_invoice_id and invoice.note_type == "standard"
    ]

    match_res = match_invoice_three_way(
        invoice=invoice,
        invoice_items=inv_items,
        po=po,
        po_items=po_items,
        grns=grns,
        grn_items=grn_items,
        sibling_invoices=siblings,
        policy=policy,
    )

    existing_case = session.exec(
        select(ExceptionCase).where(
            ExceptionCase.invoice_id == invoice.id, ExceptionCase.org_id == org_id
        )
    ).first()

    if match_res.findings and existing_case is None:
        now = datetime.now(UTC)
        case_id = f"EXC-{uuid.uuid4().hex[:6].upper()}"
        exc = ExceptionCase(
            id=case_id,
            org_id=org_id,
            invoice_id=invoice.id,
            vendor_id=invoice.vendor_id,
            primary_type=match_res.primary_type,
            findings_json=[f.to_dict() for f in match_res.findings],
            severity=match_res.severity,
            status="open",
            is_historical_seed=False,
            version=1,
            created_at=now,
            updated_at=now,
        )
        session.add(exc)
        session.flush()
        session.add(
            AuditEvent(
                id=f"AUD-MATCH-{uuid.uuid4().hex[:8]}",
                org_id=org_id,
                case_id=case_id,
                event_type="exception_created_from_match",
                actor=actor_name,
                payload_json={
                    "invoice_id": invoice.id,
                    "primary_type": match_res.primary_type,
                    "findings_count": len(match_res.findings),
                },
            )
        )
        return {
            "matched_clean": False,
            "exception_case_id": case_id,
            "findings_count": len(match_res.findings),
        }

    if existing_case is not None:
        return {
            "matched_clean": False,
            "exception_case_id": existing_case.id,
            "findings_count": len(match_res.findings),
        }

    return {"matched_clean": True, "exception_case_id": None, "findings_count": 0}


@router.get("")
def list_invoices(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    source_type: str = Query(default=""),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    invs = session.exec(
        select(Invoice).where(Invoice.org_id == auth.org_id).order_by(Invoice.created_at.desc())
    ).all()
    vendors = {
        v.id: v.name for v in session.exec(select(Vendor).where(Vendor.org_id == auth.org_id)).all()
    }
    cases_by_inv = {
        c.invoice_id: c.id
        for c in session.exec(
            select(ExceptionCase).where(ExceptionCase.org_id == auth.org_id)
        ).all()
    }
    if source_type:
        invs = [i for i in invs if i.source_type == source_type]
    if q.strip():
        needle = q.strip().lower()
        invs = [
            i
            for i in invs
            if needle in i.invoice_number.lower() or needle in vendors.get(i.vendor_id, "").lower()
        ]
    total = len(invs)
    start = (page - 1) * page_size
    return {
        "items": [
            {
                "id": i.id,
                "invoice_number": i.invoice_number,
                "vendor_id": i.vendor_id,
                "vendor_name": vendors.get(i.vendor_id, ""),
                "po_id": i.po_id,
                "currency": i.currency,
                "subtotal_paise": i.subtotal_paise,
                "tax_paise": i.tax_paise,
                "total_paise": i.total_paise,
                "source_type": i.source_type,
                "document_id": i.document_id,
                "verification_status": i.verification_status,
                "note_type": i.note_type,
                "exception_case_id": cases_by_inv.get(i.id),
                "invoice_date": i.invoice_date.isoformat(),
                "due_date": i.due_date.isoformat(),
            }
            for i in invs[start : start + page_size]
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", status_code=201, dependencies=[Depends(require_csrf)])
def create_manual_invoice(
    body: InvoiceCreateRequest,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    vendor = session.exec(
        select(Vendor).where(Vendor.id == body.vendor_id, Vendor.org_id == auth.org_id)
    ).first()
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", f"Vendor {body.vendor_id} not found.")
    if body.po_id:
        po = session.exec(
            select(PurchaseOrder).where(
                PurchaseOrder.id == body.po_id, PurchaseOrder.org_id == auth.org_id
            )
        ).first()
        if po is None:
            raise AppError(404, "PO_NOT_FOUND", f"Purchase order {body.po_id} not found.")

    inv_id = f"INV-{uuid.uuid4().hex[:8].upper()}"
    line_sub = sum(it.qty * it.unit_price_paise + it.extra_charge_paise for it in body.items)
    subtotal_paise = max(0, line_sub - body.discount_paise)
    tax_paise = sum(it.tax_paise for it in body.items)
    total_paise = subtotal_paise + tax_paise

    inv = Invoice(
        id=inv_id,
        org_id=auth.org_id,
        vendor_id=vendor.id,
        po_id=body.po_id,
        invoice_number=body.invoice_number.strip(),
        normalized_invoice_number=normalize_invoice_number(body.invoice_number),
        invoice_date=body.invoice_date,
        due_date=body.due_date,
        currency=body.currency.strip().upper(),
        discount_paise=body.discount_paise,
        subtotal_paise=subtotal_paise,
        tax_paise=tax_paise,
        total_paise=total_paise,
        source_type="manual",
        extraction_status="verified",
        verification_status="verified",
        revision_of_invoice_id=body.revision_of_invoice_id,
        note_type=body.note_type,
    )
    session.add(inv)
    session.flush()
    for it in body.items:
        session.add(
            InvoiceItem(
                id=f"INVI-{uuid.uuid4().hex[:8].upper()}",
                org_id=auth.org_id,
                invoice_id=inv_id,
                line_ref=it.line_ref.strip(),
                description=it.description.strip(),
                qty=it.qty,
                unit_price_paise=it.unit_price_paise,
                extra_charge_paise=it.extra_charge_paise,
                tax_paise=it.tax_paise,
            )
        )
    session.flush()
    match_summary = run_invoice_match(session, auth.org_id, inv, auth.full_name)
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(inv)
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "total_paise": inv.total_paise,
        **match_summary,
    }


@router.get("/{invoice_id}")
def get_invoice_detail(
    invoice_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    inv = session.exec(
        select(Invoice).where(Invoice.id == invoice_id, Invoice.org_id == auth.org_id)
    ).first()
    if inv is None:
        raise AppError(404, "INVOICE_NOT_FOUND", f"Invoice {invoice_id} not found.")
    vendor = session.exec(
        select(Vendor).where(Vendor.id == inv.vendor_id, Vendor.org_id == auth.org_id)
    ).first()
    items = session.exec(
        select(InvoiceItem).where(
            InvoiceItem.invoice_id == inv.id, InvoiceItem.org_id == auth.org_id
        )
    ).all()
    exc = session.exec(
        select(ExceptionCase).where(
            ExceptionCase.invoice_id == inv.id, ExceptionCase.org_id == auth.org_id
        )
    ).first()
    return {
        "invoice": {
            "id": inv.id,
            "invoice_number": inv.invoice_number,
            "vendor_id": inv.vendor_id,
            "vendor_name": vendor.name if vendor else "",
            "po_id": inv.po_id,
            "currency": inv.currency,
            "discount_paise": inv.discount_paise,
            "subtotal_paise": inv.subtotal_paise,
            "tax_paise": inv.tax_paise,
            "total_paise": inv.total_paise,
            "source_type": inv.source_type,
            "document_id": inv.document_id,
            "verification_status": inv.verification_status,
            "note_type": inv.note_type,
            "revision_of_invoice_id": inv.revision_of_invoice_id,
            "invoice_date": inv.invoice_date.isoformat(),
            "due_date": inv.due_date.isoformat(),
        },
        "items": [
            {
                "id": it.id,
                "line_ref": it.line_ref,
                "description": it.description,
                "qty": it.qty,
                "unit_price_paise": it.unit_price_paise,
                "extra_charge_paise": it.extra_charge_paise,
                "tax_paise": it.tax_paise,
            }
            for it in items
        ],
        "exception_case": (
            {"id": exc.id, "primary_type": exc.primary_type, "status": exc.status} if exc else None
        ),
    }


@router.post("/{invoice_id}/match", dependencies=[Depends(require_csrf)])
def trigger_invoice_match(
    invoice_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    inv = session.exec(
        select(Invoice).where(Invoice.id == invoice_id, Invoice.org_id == auth.org_id)
    ).first()
    if inv is None:
        raise AppError(404, "INVOICE_NOT_FOUND", "Invoice not found.")
    summary = run_invoice_match(session, auth.org_id, inv, auth.full_name)
    session.commit()
    return summary
