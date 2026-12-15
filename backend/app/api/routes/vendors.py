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
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import encrypt_mfa_secret
from app.core.tenant import set_tenant_context
from app.models.entities import (
    AuditEvent,
    Document,
    Invoice,
    PurchaseOrder,
    Vendor,
    VendorBankChangeRequest,
)

router = APIRouter(prefix="/vendors", tags=["vendors"])


def _mask_tail4(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 4:
        return "*" * len(cleaned)
    return f"{'*' * (len(cleaned) - 4)}{cleaned[-4:]}"


def _serialize_vendor(v: Vendor) -> dict:
    return {
        "id": v.id,
        "org_id": v.org_id,
        "vendor_code": v.vendor_code,
        "name": v.name,
        "legal_name": v.legal_name or v.name,
        "trading_name": v.trading_name,
        "gstin": v.gstin,
        "pan_masked": v.pan_masked,
        "registered_address": v.registered_address,
        "billing_address": v.billing_address,
        "contact_name": v.contact_name,
        "contact_email": v.contact_email,
        "contact_phone": v.contact_phone,
        "currency": v.currency,
        "msme_category": v.msme_category,
        "msme_verified": v.msme_verified,
        "bank_account_masked": v.bank_account_masked,
        "bank_ifsc": v.bank_ifsc,
        "bank_beneficiary_name": v.bank_beneficiary_name,
        "registration_status": v.registration_status,
        "written_terms": v.written_terms,
        "active": v.active,
        "archived_at": v.archived_at.isoformat() if v.archived_at else None,
        "created_at": v.created_at.isoformat(),
        "updated_at": v.updated_at.isoformat(),
    }


class VendorCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    vendor_code: str | None = Field(default=None, max_length=40)
    legal_name: str = Field(default="", max_length=200)
    trading_name: str = Field(default="", max_length=160)
    gstin: str = Field(default="", max_length=20)
    pan: str = Field(default="", max_length=20)
    registered_address: str = Field(default="", max_length=400)
    billing_address: str = Field(default="", max_length=400)
    contact_name: str = Field(default="", max_length=120)
    contact_email: str = Field(default="", max_length=160)
    contact_phone: str = Field(default="", max_length=40)
    currency: str = Field(default="INR", max_length=8)
    msme_category: str = Field(default="none", pattern="^(none|micro|small|medium)$")
    msme_verified: bool = False
    bank_account_number: str = Field(default="", max_length=40)
    bank_ifsc: str = Field(default="", max_length=20)
    bank_beneficiary_name: str = Field(default="", max_length=160)
    registration_status: str = Field(default="registered", pattern="^(registered|unregistered)$")
    written_terms: str = Field(default="Net 30", max_length=80)


class VendorUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    legal_name: str | None = Field(default=None, max_length=200)
    trading_name: str | None = Field(default=None, max_length=160)
    gstin: str | None = Field(default=None, max_length=20)
    registered_address: str | None = Field(default=None, max_length=400)
    billing_address: str | None = Field(default=None, max_length=400)
    contact_name: str | None = Field(default=None, max_length=120)
    contact_email: str | None = Field(default=None, max_length=160)
    contact_phone: str | None = Field(default=None, max_length=40)
    currency: str | None = Field(default=None, max_length=8)
    msme_category: str | None = Field(default=None, pattern="^(none|micro|small|medium)$")
    msme_verified: bool | None = None
    registration_status: str | None = Field(default=None, pattern="^(registered|unregistered)$")
    written_terms: str | None = Field(default=None, max_length=80)


class BankChangeCreateRequest(BaseModel):
    bank_account_number: str = Field(min_length=6, max_length=40)
    bank_ifsc: str = Field(min_length=4, max_length=20)
    beneficiary_name: str = Field(min_length=2, max_length=160)


class BankChangeReviewRequest(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    note: str = Field(default="", max_length=300)


@router.get("")
def list_vendors(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    q: str = Query(default=""),
    status: str = Query(default="active"),
    msme_category: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    rows = session.exec(select(Vendor).where(Vendor.org_id == auth.org_id)).all()
    if status == "active":
        rows = [v for v in rows if v.active and v.archived_at is None]
    elif status == "archived":
        rows = [v for v in rows if not v.active or v.archived_at is not None]
    if msme_category:
        rows = [v for v in rows if v.msme_category == msme_category]
    if q.strip():
        needle = q.strip().lower()
        rows = [
            v
            for v in rows
            if needle in v.name.lower()
            or needle in (v.legal_name or "").lower()
            or needle in (v.vendor_code or "").lower()
            or needle in (v.gstin or "").lower()
        ]
    rows.sort(key=lambda v: v.name.lower())
    total = len(rows)
    start = (page - 1) * page_size
    items = [_serialize_vendor(v) for v in rows[start : start + page_size]]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("", status_code=201, dependencies=[Depends(require_csrf)])
def create_vendor(
    body: VendorCreateRequest,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    now = datetime.now(UTC)
    vendor_id = f"VND-{uuid.uuid4().hex[:8].upper()}"
    code = (body.vendor_code or vendor_id).strip().upper()
    if session.exec(
        select(Vendor).where(Vendor.org_id == auth.org_id, Vendor.vendor_code == code)
    ).first():
        raise AppError(409, "DUPLICATE_VENDOR_CODE", f"Vendor code {code} already exists.")

    pan_clean = body.pan.strip().upper()
    bank_clean = body.bank_account_number.strip()
    vendor = Vendor(
        id=vendor_id,
        org_id=auth.org_id,
        vendor_code=code,
        name=body.name.strip(),
        legal_name=(body.legal_name or body.name).strip(),
        trading_name=body.trading_name.strip(),
        gstin=body.gstin.strip().upper(),
        pan_encrypted=encrypt_mfa_secret(pan_clean, settings) if pan_clean else None,
        pan_masked=_mask_tail4(pan_clean),
        registered_address=body.registered_address.strip(),
        billing_address=body.billing_address.strip(),
        contact_name=body.contact_name.strip(),
        contact_email=body.contact_email.strip(),
        contact_phone=body.contact_phone.strip(),
        currency=body.currency.strip().upper(),
        msme_category=body.msme_category,
        msme_verified=body.msme_verified,
        bank_account_encrypted=encrypt_mfa_secret(bank_clean, settings) if bank_clean else None,
        bank_account_masked=_mask_tail4(bank_clean),
        bank_ifsc=body.bank_ifsc.strip().upper(),
        bank_beneficiary_name=body.bank_beneficiary_name.strip(),
        registration_status=body.registration_status,
        written_terms=body.written_terms.strip(),
        active=True,
        created_at=now,
        updated_at=now,
    )
    session.add(vendor)
    session.flush()
    session.add(
        AuditEvent(
            id=f"AUD-VND-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="vendor",
            entity_id=vendor_id,
            event_type="vendor_created",
            actor=auth.full_name,
            payload_json={"vendor_id": vendor_id, "vendor_code": code, "name": vendor.name},
            created_at=now,
        )
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(vendor)
    return _serialize_vendor(vendor)


@router.get("/{vendor_id}")
def get_vendor_detail(
    vendor_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    vendor = session.exec(
        select(Vendor).where(Vendor.id == vendor_id, Vendor.org_id == auth.org_id)
    ).first()
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", f"Vendor {vendor_id} not found.")

    bank_requests = session.exec(
        select(VendorBankChangeRequest)
        .where(
            VendorBankChangeRequest.vendor_id == vendor_id,
            VendorBankChangeRequest.org_id == auth.org_id,
        )
        .order_by(VendorBankChangeRequest.created_at.desc())
    ).all()
    docs = session.exec(
        select(Document)
        .where(
            Document.entity_type == "vendor",
            Document.entity_id == vendor_id,
            Document.org_id == auth.org_id,
        )
        .order_by(Document.created_at.desc())
    ).all()
    audits = session.exec(
        select(AuditEvent)
        .where(AuditEvent.entity_id == vendor_id, AuditEvent.org_id == auth.org_id)
        .order_by(AuditEvent.created_at.desc())
    ).all()
    return {
        "vendor": _serialize_vendor(vendor),
        "bank_change_requests": [
            {
                "id": r.id,
                "new_bank_account_masked": r.new_bank_account_masked,
                "new_bank_ifsc": r.new_bank_ifsc,
                "new_beneficiary_name": r.new_beneficiary_name,
                "status": r.status,
                "requested_by_user_id": r.requested_by_user_id,
                "reviewed_by_user_id": r.reviewed_by_user_id,
                "review_note": r.review_note,
                "created_at": r.created_at.isoformat(),
                "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
            }
            for r in bank_requests
        ],
        "documents": [
            {
                "id": d.id,
                "filename": d.filename,
                "scan_status": d.scan_status,
                "pipeline_status": d.pipeline_status,
                "created_at": d.created_at.isoformat(),
            }
            for d in docs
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


@router.patch("/{vendor_id}", dependencies=[Depends(require_csrf)])
def update_vendor(
    vendor_id: str,
    body: VendorUpdateRequest,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    vendor = session.exec(
        select(Vendor).where(Vendor.id == vendor_id, Vendor.org_id == auth.org_id)
    ).first()
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", f"Vendor {vendor_id} not found.")

    updates = body.model_dump(exclude_none=True)
    for k, val in updates.items():
        if isinstance(val, str):
            val = val.strip()
            if k in {"gstin", "currency"}:
                val = val.upper()
        setattr(vendor, k, val)
    vendor.updated_at = datetime.now(UTC)
    session.add(vendor)
    session.add(
        AuditEvent(
            id=f"AUD-VND-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="vendor",
            entity_id=vendor_id,
            event_type="vendor_updated",
            actor=auth.full_name,
            payload_json={"updated_fields": sorted(updates.keys())},
        )
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(vendor)
    return _serialize_vendor(vendor)


@router.post("/{vendor_id}/archive", dependencies=[Depends(require_csrf)])
def archive_vendor(
    vendor_id: str,
    auth: Annotated[AuthContext, Depends(require_roles("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN"))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    vendor = session.exec(
        select(Vendor).where(Vendor.id == vendor_id, Vendor.org_id == auth.org_id)
    ).first()
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", f"Vendor {vendor_id} not found.")
    now = datetime.now(UTC)
    vendor.active = False
    vendor.archived_at = now
    vendor.updated_at = now
    session.add(vendor)
    session.add(
        AuditEvent(
            id=f"AUD-VND-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="vendor",
            entity_id=vendor_id,
            event_type="vendor_archived",
            actor=auth.full_name,
            payload_json={"vendor_id": vendor_id},
        )
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(vendor)
    return _serialize_vendor(vendor)


@router.post("/{vendor_id}/activate", dependencies=[Depends(require_csrf)])
def activate_vendor(
    vendor_id: str,
    auth: Annotated[AuthContext, Depends(require_roles("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN"))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    vendor = session.exec(
        select(Vendor).where(Vendor.id == vendor_id, Vendor.org_id == auth.org_id)
    ).first()
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", f"Vendor {vendor_id} not found.")
    vendor.active = True
    vendor.archived_at = None
    vendor.updated_at = datetime.now(UTC)
    session.add(vendor)
    session.add(
        AuditEvent(
            id=f"AUD-VND-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="vendor",
            entity_id=vendor_id,
            event_type="vendor_activated",
            actor=auth.full_name,
            payload_json={"vendor_id": vendor_id},
        )
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(vendor)
    return _serialize_vendor(vendor)


@router.delete("/{vendor_id}", dependencies=[Depends(require_csrf)])
def delete_vendor_blocked(
    vendor_id: str,
    auth: Annotated[AuthContext, Depends(require_roles("FINANCE_ADMIN"))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    has_po = session.exec(
        select(PurchaseOrder).where(
            PurchaseOrder.vendor_id == vendor_id, PurchaseOrder.org_id == auth.org_id
        )
    ).first()
    has_inv = session.exec(
        select(Invoice).where(Invoice.vendor_id == vendor_id, Invoice.org_id == auth.org_id)
    ).first()
    if has_po or has_inv:
        raise AppError(
            409,
            "VENDOR_REFERENCED",
            "Vendors referenced by purchase orders or invoices cannot be deleted; archive instead.",
        )
    raise AppError(
        405,
        "USE_ARCHIVE",
        "Hard deletion of vendors is disabled for audit integrity; use POST /archive.",
    )


@router.post(
    "/{vendor_id}/bank-change-requests", status_code=201, dependencies=[Depends(require_csrf)]
)
def request_bank_change(
    vendor_id: str,
    body: BankChangeCreateRequest,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    vendor = session.exec(
        select(Vendor).where(Vendor.id == vendor_id, Vendor.org_id == auth.org_id)
    ).first()
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", f"Vendor {vendor_id} not found.")

    acct_clean = body.bank_account_number.strip()
    req = VendorBankChangeRequest(
        id=f"VBCR-{uuid.uuid4().hex[:8].upper()}",
        org_id=auth.org_id,
        vendor_id=vendor_id,
        requested_by_user_id=auth.user_id,
        new_bank_account_encrypted=encrypt_mfa_secret(acct_clean, settings),
        new_bank_account_masked=_mask_tail4(acct_clean),
        new_bank_ifsc=body.bank_ifsc.strip().upper(),
        new_beneficiary_name=body.beneficiary_name.strip(),
        status="pending_approval",
    )
    session.add(req)
    session.add(
        AuditEvent(
            id=f"AUD-VBCR-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="vendor",
            entity_id=vendor_id,
            event_type="vendor_bank_change_requested",
            actor=auth.full_name,
            payload_json={"request_id": req.id, "masked_account": req.new_bank_account_masked},
        )
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(req)
    return {
        "id": req.id,
        "status": req.status,
        "new_bank_account_masked": req.new_bank_account_masked,
        "new_bank_ifsc": req.new_bank_ifsc,
        "new_beneficiary_name": req.new_beneficiary_name,
    }


@router.post(
    "/{vendor_id}/bank-change-requests/{req_id}/review",
    dependencies=[Depends(require_csrf)],
)
def review_bank_change(
    vendor_id: str,
    req_id: str,
    body: BankChangeReviewRequest,
    auth: Annotated[AuthContext, Depends(require_roles("CONTROLLER", "FINANCE_ADMIN"))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    req = session.exec(
        select(VendorBankChangeRequest).where(
            VendorBankChangeRequest.id == req_id,
            VendorBankChangeRequest.vendor_id == vendor_id,
            VendorBankChangeRequest.org_id == auth.org_id,
        )
    ).first()
    if req is None:
        raise AppError(404, "REQUEST_NOT_FOUND", "Bank change request not found.")
    if req.status != "pending_approval":
        raise AppError(409, "ALREADY_REVIEWED", "Bank change request already reviewed.")
    if req.requested_by_user_id == auth.user_id:
        raise AppError(
            403,
            "MAKER_CHECKER_VIOLATION",
            "Requester cannot approve or reject their own bank-account change.",
        )

    vendor = session.exec(
        select(Vendor).where(Vendor.id == vendor_id, Vendor.org_id == auth.org_id)
    ).first()
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", "Vendor not found.")

    now = datetime.now(UTC)
    req.reviewed_by_user_id = auth.user_id
    req.review_note = body.note.strip()
    req.reviewed_at = now
    if body.decision == "approve":
        req.status = "approved"
        vendor.bank_account_encrypted = req.new_bank_account_encrypted
        vendor.bank_account_masked = req.new_bank_account_masked
        vendor.bank_ifsc = req.new_bank_ifsc
        vendor.bank_beneficiary_name = req.new_beneficiary_name
        vendor.updated_at = now
        session.add(vendor)
    else:
        req.status = "rejected"

    session.add(req)
    session.add(
        AuditEvent(
            id=f"AUD-VBCR-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="vendor",
            entity_id=vendor_id,
            event_type=f"vendor_bank_change_{req.status}",
            actor=auth.full_name,
            payload_json={"request_id": req.id, "note": req.review_note},
        )
    )
    req_id_val = req.id
    req_status = req.status
    session.commit()
    return {"id": req_id_val, "status": req_status}
