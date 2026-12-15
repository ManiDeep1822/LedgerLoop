import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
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
    Document,
    GoodsReceiptNote,
    GRNItem,
    POItem,
    PurchaseOrder,
    Vendor,
)

router = APIRouter(prefix="/procurement", tags=["procurement"])


def _calc_po_totals(items: list[dict]) -> tuple[int, int, int]:
    """Deterministic integer-paise calculation for PO discount, tax, and total."""
    discount_sum = 0
    tax_sum = 0
    total = 0
    for it in items:
        gross = it["ordered_qty"] * it["unit_price_paise"]
        disc = min(gross, it.get("discount_paise", 0))
        net = gross - disc
        tax_bps = it.get("tax_bps", 1800)
        line_tax = int(
            (Decimal(net) * Decimal(tax_bps) / Decimal(10000)).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        discount_sum += disc
        tax_sum += line_tax
        total += net + line_tax
    return discount_sum, tax_sum, total


class POItemInput(BaseModel):
    line_ref: str = Field(min_length=1, max_length=24)
    description: str = Field(min_length=1, max_length=200)
    uom: str = Field(default="EA", max_length=16)
    ordered_qty: int = Field(gt=0)
    unit_price_paise: int = Field(gt=0)
    discount_paise: int = Field(default=0, ge=0)
    tax_bps: int = Field(default=1800, ge=0, le=5000)


class POCreateRequest(BaseModel):
    vendor_id: str
    po_number: str | None = Field(default=None, max_length=40)
    currency: str = Field(default="INR", max_length=8)
    expected_delivery_date: datetime | None = None
    notes: str = Field(default="", max_length=400)
    status: str = Field(default="draft", pattern="^(draft|issued)$")
    items: list[POItemInput] = Field(min_length=1)


class POUpdateRequest(BaseModel):
    expected_delivery_date: datetime | None = None
    notes: str | None = Field(default=None, max_length=400)
    items: list[POItemInput] | None = None


class GRNItemInput(BaseModel):
    line_ref: str = Field(min_length=1, max_length=24)
    received_qty: int = Field(ge=0)
    rejected_qty: int = Field(default=0, ge=0)


class GRNCreateRequest(BaseModel):
    po_id: str
    grn_number: str | None = Field(default=None, max_length=40)
    delivery_ref: str = Field(default="", max_length=80)
    warehouse_location: str = Field(default="Main Warehouse", max_length=120)
    notes: str = Field(default="", max_length=400)
    items: list[GRNItemInput] = Field(min_length=1)


def _serialize_po(po: PurchaseOrder, vendor_name: str = "") -> dict:
    return {
        "id": po.id,
        "org_id": po.org_id,
        "po_number": po.po_number or po.id,
        "vendor_id": po.vendor_id,
        "vendor_name": vendor_name,
        "status": po.status,
        "currency": po.currency,
        "discount_paise": po.discount_paise,
        "tax_paise": po.tax_paise,
        "total_paise": po.total_paise,
        "expected_delivery_date": (
            po.expected_delivery_date.isoformat() if po.expected_delivery_date else None
        ),
        "notes": po.notes,
        "revision_number": po.revision_number,
        "issued_at": po.issued_at.isoformat() if po.issued_at else None,
        "created_at": po.created_at.isoformat(),
        "updated_at": po.updated_at.isoformat(),
    }


@router.get("/purchase-orders")
def list_purchase_orders(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    status: str = Query(default=""),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    pos = session.exec(
        select(PurchaseOrder)
        .where(PurchaseOrder.org_id == auth.org_id)
        .order_by(PurchaseOrder.created_at.desc())
    ).all()
    vendors = {
        v.id: v.name for v in session.exec(select(Vendor).where(Vendor.org_id == auth.org_id)).all()
    }
    if status:
        pos = [p for p in pos if p.status == status]
    if q.strip():
        needle = q.strip().lower()
        pos = [
            p
            for p in pos
            if needle in (p.po_number or p.id).lower()
            or needle in vendors.get(p.vendor_id, "").lower()
        ]
    total = len(pos)
    start = (page - 1) * page_size
    return {
        "items": [
            _serialize_po(p, vendors.get(p.vendor_id, "")) for p in pos[start : start + page_size]
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/purchase-orders", status_code=201, dependencies=[Depends(require_csrf)])
def create_purchase_order(
    body: POCreateRequest,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    vendor = session.exec(
        select(Vendor).where(Vendor.id == body.vendor_id, Vendor.org_id == auth.org_id)
    ).first()
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", f"Vendor {body.vendor_id} not found.")
    if not vendor.active:
        raise AppError(409, "VENDOR_ARCHIVED", "Cannot create purchase order for archived vendor.")

    now = datetime.now(UTC)
    po_id = f"PO-{uuid.uuid4().hex[:8].upper()}"
    po_number = (body.po_number or po_id).strip().upper()
    if session.exec(
        select(PurchaseOrder).where(
            PurchaseOrder.org_id == auth.org_id, PurchaseOrder.po_number == po_number
        )
    ).first():
        raise AppError(409, "DUPLICATE_PO_NUMBER", f"PO number {po_number} already exists.")

    item_dicts = [it.model_dump() for it in body.items]
    discount_paise, tax_paise, total_paise = _calc_po_totals(item_dicts)

    po = PurchaseOrder(
        id=po_id,
        org_id=auth.org_id,
        vendor_id=vendor.id,
        po_number=po_number,
        status=body.status,
        currency=body.currency.strip().upper(),
        discount_paise=discount_paise,
        tax_paise=tax_paise,
        total_paise=total_paise,
        expected_delivery_date=body.expected_delivery_date,
        notes=body.notes.strip(),
        revision_number=1,
        issued_at=now if body.status == "issued" else None,
        issued_by_user_id=auth.user_id if body.status == "issued" else None,
        created_at=now,
        updated_at=now,
    )
    session.add(po)
    session.flush()
    for it in body.items:
        session.add(
            POItem(
                id=f"POI-{uuid.uuid4().hex[:8].upper()}",
                org_id=auth.org_id,
                po_id=po_id,
                line_ref=it.line_ref.strip(),
                description=it.description.strip(),
                uom=it.uom.strip(),
                ordered_qty=it.ordered_qty,
                received_qty=0,
                unit_price_paise=it.unit_price_paise,
                discount_paise=it.discount_paise,
                tax_bps=it.tax_bps,
            )
        )
    session.add(
        AuditEvent(
            id=f"AUD-PO-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="purchase_order",
            entity_id=po_id,
            event_type=f"po_created_{body.status}",
            actor=auth.full_name,
            payload_json={"po_number": po_number, "total_paise": total_paise},
        )
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(po)
    return _serialize_po(po, vendor.name)


@router.get("/purchase-orders/{po_id}")
def get_purchase_order_detail(
    po_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    po = session.exec(
        select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.org_id == auth.org_id)
    ).first()
    if po is None:
        raise AppError(404, "PO_NOT_FOUND", f"Purchase order {po_id} not found.")
    vendor = session.exec(
        select(Vendor).where(Vendor.id == po.vendor_id, Vendor.org_id == auth.org_id)
    ).first()
    items = session.exec(
        select(POItem).where(POItem.po_id == po.id, POItem.org_id == auth.org_id)
    ).all()
    grns = session.exec(
        select(GoodsReceiptNote)
        .where(GoodsReceiptNote.po_id == po.id, GoodsReceiptNote.org_id == auth.org_id)
        .order_by(GoodsReceiptNote.accepted_date.desc())
    ).all()
    docs = session.exec(
        select(Document).where(
            Document.entity_type == "purchase_order",
            Document.entity_id == po.id,
            Document.org_id == auth.org_id,
        )
    ).all()
    audits = session.exec(
        select(AuditEvent)
        .where(AuditEvent.entity_id == po.id, AuditEvent.org_id == auth.org_id)
        .order_by(AuditEvent.created_at.desc())
    ).all()
    return {
        "purchase_order": _serialize_po(po, vendor.name if vendor else ""),
        "items": [
            {
                "id": it.id,
                "line_ref": it.line_ref,
                "description": it.description,
                "uom": it.uom,
                "ordered_qty": it.ordered_qty,
                "received_qty": it.received_qty,
                "unit_price_paise": it.unit_price_paise,
                "discount_paise": it.discount_paise,
                "tax_bps": it.tax_bps,
            }
            for it in items
        ],
        "goods_receipts": [
            {
                "id": g.id,
                "grn_number": g.grn_number or g.id,
                "delivery_ref": g.delivery_ref,
                "warehouse_location": g.warehouse_location,
                "accepted_date": g.accepted_date.isoformat(),
            }
            for g in grns
        ],
        "documents": [
            {"id": d.id, "filename": d.filename, "pipeline_status": d.pipeline_status} for d in docs
        ],
        "audit_events": [
            {
                "id": a.id,
                "event_type": a.event_type,
                "actor": a.actor,
                "payload": a.payload_json,
                "created_at": a.created_at.isoformat(),
            }
            for a in audits
        ],
    }


@router.patch("/purchase-orders/{po_id}", dependencies=[Depends(require_csrf)])
def update_draft_po(
    po_id: str,
    body: POUpdateRequest,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    po = session.exec(
        select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.org_id == auth.org_id)
    ).first()
    if po is None:
        raise AppError(404, "PO_NOT_FOUND", "Purchase order not found.")
    if po.status != "draft":
        raise AppError(
            409,
            "PO_IMMUTABLE",
            f"Cannot modify purchase order in '{po.status}' status; only draft POs may be edited.",
        )

    now = datetime.now(UTC)
    if body.expected_delivery_date is not None:
        po.expected_delivery_date = body.expected_delivery_date
    if body.notes is not None:
        po.notes = body.notes.strip()
    if body.items is not None:
        existing_items = session.exec(
            select(POItem).where(POItem.po_id == po.id, POItem.org_id == auth.org_id)
        ).all()
        for old in existing_items:
            session.delete(old)
        session.flush()
        disc, tax, total = _calc_po_totals([it.model_dump() for it in body.items])
        po.discount_paise = disc
        po.tax_paise = tax
        po.total_paise = total
        for it in body.items:
            session.add(
                POItem(
                    id=f"POI-{uuid.uuid4().hex[:8].upper()}",
                    org_id=auth.org_id,
                    po_id=po.id,
                    line_ref=it.line_ref.strip(),
                    description=it.description.strip(),
                    uom=it.uom.strip(),
                    ordered_qty=it.ordered_qty,
                    received_qty=0,
                    unit_price_paise=it.unit_price_paise,
                    discount_paise=it.discount_paise,
                    tax_bps=it.tax_bps,
                )
            )
    po.revision_number += 1
    po.updated_at = now
    session.add(po)
    session.add(
        AuditEvent(
            id=f"AUD-PO-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="purchase_order",
            entity_id=po.id,
            event_type="po_draft_updated",
            actor=auth.full_name,
            payload_json={"revision": po.revision_number},
        )
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(po)
    return _serialize_po(po)


@router.post("/purchase-orders/{po_id}/issue", dependencies=[Depends(require_csrf)])
def issue_purchase_order(
    po_id: str,
    auth: Annotated[AuthContext, Depends(require_roles("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN"))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    po = session.exec(
        select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.org_id == auth.org_id)
    ).first()
    if po is None:
        raise AppError(404, "PO_NOT_FOUND", "Purchase order not found.")
    if po.status != "draft":
        raise AppError(409, "INVALID_STATUS", f"PO is already '{po.status}'.")
    now = datetime.now(UTC)
    po.status = "issued"
    po.issued_at = now
    po.issued_by_user_id = auth.user_id
    po.updated_at = now
    session.add(po)
    session.add(
        AuditEvent(
            id=f"AUD-PO-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="purchase_order",
            entity_id=po.id,
            event_type="po_issued",
            actor=auth.full_name,
            payload_json={"po_id": po.id},
        )
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(po)
    return _serialize_po(po)


@router.post("/purchase-orders/{po_id}/cancel", dependencies=[Depends(require_csrf)])
def cancel_purchase_order(
    po_id: str,
    auth: Annotated[AuthContext, Depends(require_roles("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN"))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    po = session.exec(
        select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.org_id == auth.org_id)
    ).first()
    if po is None:
        raise AppError(404, "PO_NOT_FOUND", "Purchase order not found.")
    if po.status not in {"draft", "issued"}:
        raise AppError(409, "INVALID_STATUS", f"Cannot cancel PO in '{po.status}' status.")
    po.status = "cancelled"
    po.updated_at = datetime.now(UTC)
    session.add(po)
    session.add(
        AuditEvent(
            id=f"AUD-PO-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="purchase_order",
            entity_id=po.id,
            event_type="po_cancelled",
            actor=auth.full_name,
            payload_json={"po_id": po.id},
        )
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(po)
    return _serialize_po(po)


@router.get("/goods-receipts")
def list_goods_receipts(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    po_id: str = Query(default=""),
):
    stmt = select(GoodsReceiptNote).where(GoodsReceiptNote.org_id == auth.org_id)
    if po_id:
        stmt = stmt.where(GoodsReceiptNote.po_id == po_id)
    grns = session.exec(stmt.order_by(GoodsReceiptNote.accepted_date.desc())).all()
    items_by_grn: dict[str, list[dict]] = {}
    for gi in session.exec(select(GRNItem).where(GRNItem.org_id == auth.org_id)).all():
        items_by_grn.setdefault(gi.grn_id, []).append(
            {
                "line_ref": gi.line_ref,
                "received_qty": gi.received_qty,
                "rejected_qty": gi.rejected_qty,
            }
        )
    return {
        "items": [
            {
                "id": g.id,
                "po_id": g.po_id,
                "grn_number": g.grn_number or g.id,
                "delivery_ref": g.delivery_ref,
                "warehouse_location": g.warehouse_location,
                "verification_status": g.verification_status,
                "accepted_date": g.accepted_date.isoformat(),
                "items": items_by_grn.get(g.id, []),
            }
            for g in grns
        ]
    }


@router.post("/goods-receipts", status_code=201, dependencies=[Depends(require_csrf)])
def create_goods_receipt(
    body: GRNCreateRequest,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    po_stmt = select(PurchaseOrder).where(
        PurchaseOrder.id == body.po_id, PurchaseOrder.org_id == auth.org_id
    )
    if session.bind and session.bind.dialect.name == "postgresql":
        po_stmt = po_stmt.with_for_update()
    po = session.exec(po_stmt).first()
    if po is None:
        raise AppError(404, "PO_NOT_FOUND", f"Purchase order {body.po_id} not found.")
    if po.status not in {"issued", "partially_received"}:
        raise AppError(
            409, "PO_NOT_RECEIVABLE", f"PO in '{po.status}' status cannot receive goods."
        )

    po_items_stmt = select(POItem).where(POItem.po_id == po.id, POItem.org_id == auth.org_id)
    if session.bind and session.bind.dialect.name == "postgresql":
        po_items_stmt = po_items_stmt.with_for_update()
    po_items = {it.line_ref: it for it in session.exec(po_items_stmt).all()}

    now = datetime.now(UTC)
    grn_id = f"GRN-{uuid.uuid4().hex[:8].upper()}"
    grn_number = (body.grn_number or grn_id).strip().upper()
    grn = GoodsReceiptNote(
        id=grn_id,
        org_id=auth.org_id,
        po_id=po.id,
        grn_number=grn_number,
        delivery_ref=body.delivery_ref.strip(),
        warehouse_location=body.warehouse_location.strip(),
        verification_status="verified",
        notes=body.notes.strip(),
        accepted_date=now,
        created_at=now,
    )
    session.add(grn)
    session.flush()

    for line in body.items:
        po_item = po_items.get(line.line_ref.strip())
        if po_item is None:
            raise AppError(404, "PO_LINE_NOT_FOUND", f"PO line {line.line_ref} not found.")
        if line.received_qty + po_item.received_qty > po_item.ordered_qty:
            raise AppError(
                409,
                "OVER_RECEIPT",
                f"Line {line.line_ref}: receiving {line.received_qty} exceeds remaining "
                f"{po_item.ordered_qty - po_item.received_qty} units.",
            )
        po_item.received_qty += line.received_qty
        session.add(po_item)
        session.add(
            GRNItem(
                id=f"GRNI-{uuid.uuid4().hex[:8].upper()}",
                org_id=auth.org_id,
                grn_id=grn_id,
                line_ref=line.line_ref.strip(),
                received_qty=line.received_qty,
                rejected_qty=line.rejected_qty,
            )
        )

    all_received = all(it.received_qty >= it.ordered_qty for it in po_items.values())
    po.status = "received" if all_received else "partially_received"
    po.updated_at = now
    session.add(po)
    session.add(
        AuditEvent(
            id=f"AUD-GRN-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="goods_receipt",
            entity_id=grn_id,
            event_type="grn_created",
            actor=auth.full_name,
            payload_json={"po_id": po.id, "po_status": po.status},
        )
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(grn)
    return {
        "id": grn.id,
        "grn_number": grn.grn_number,
        "po_id": po.id,
        "po_status": po.status,
        "accepted_date": grn.accepted_date.isoformat(),
    }
