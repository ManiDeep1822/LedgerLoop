from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.responses import Response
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
    PaymentBatch,
    PaymentExport,
    PaymentItem,
    SettlementEvidence,
    Vendor,
)
from app.services.payments import (
    authorize_payment_batch,
    cancel_payment_batch,
    create_payment_batch,
    export_payment_batch_csv,
    record_settlement_evidence,
    reverse_settled_payment,
    submit_payment_batch,
)

router = APIRouter(tags=["payments"])
ADMIN_ROLES = ("CONTROLLER", "FINANCE_ADMIN")
LEAD_ROLES = ("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN")


class BatchItemIn(BaseModel):
    payable_id: str
    amount_paise: int = Field(gt=0)
    idempotency_key: str | None = None


class BatchCreateIn(BaseModel):
    currency: str = "INR"
    items: list[BatchItemIn] = Field(min_length=1)


class SettlementIn(BaseModel):
    payment_item_id: str
    settlement_date: date
    utr_reference: str = Field(min_length=2, max_length=64)
    confirmed_amount_paise: int = Field(ge=0)
    period_id: str
    status: str = "verified"
    evidence_note: str = ""
    evidence_document_id: str | None = None
    evidence_type: str = "utr_advice"


class ReverseSettlementIn(BaseModel):
    reversal_date: date
    period_id: str
    reason: str = "Payment returned / reversed"


@router.get("/payments")
def list_payment_batches(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    status: str | None = None,
) -> dict[str, Any]:
    stmt = (
        select(PaymentBatch)
        .where(PaymentBatch.org_id == auth.org_id)
        .order_by(PaymentBatch.created_at.desc())
    )
    if status:
        stmt = stmt.where(PaymentBatch.status == status)
    batches = session.exec(stmt).all()
    return {
        "items": [
            {
                "id": b.id,
                "batch_number": b.batch_number,
                "currency": b.currency,
                "total_amount_paise": b.total_amount_paise,
                "status": b.status,
                "maker_user_id": b.maker_user_id,
                "checker_user_id": b.checker_user_id,
                "authorized_at": b.authorized_at.isoformat() if b.authorized_at else None,
                "exported_at": b.exported_at.isoformat() if b.exported_at else None,
                "created_at": b.created_at.isoformat(),
            }
            for b in batches
        ]
    }


@router.post("/payments")
def create_payment_batch_route(
    body: BatchCreateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    batch, _ = create_payment_batch(
        session,
        org_id=auth.org_id,
        maker_user_id=auth.user_id,
        currency=body.currency,
        items=[it.model_dump() for it in body.items],
    )
    bid = batch.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(PaymentBatch).where(PaymentBatch.org_id == auth.org_id, PaymentBatch.id == bid)
    ).one()
    return {
        "id": fresh.id,
        "batch_number": fresh.batch_number,
        "status": fresh.status,
        "total_amount_paise": fresh.total_amount_paise,
    }


@router.get("/payments/{batch_id}")
def get_payment_batch_detail(
    batch_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    b = session.exec(
        select(PaymentBatch).where(PaymentBatch.org_id == auth.org_id, PaymentBatch.id == batch_id)
    ).first()
    if b is None:
        raise AppError(404, "BATCH_NOT_FOUND", "Payment batch not found.")
    items = list(
        session.exec(
            select(PaymentItem, Vendor)
            .join(
                Vendor, (Vendor.id == PaymentItem.vendor_id) & (Vendor.org_id == PaymentItem.org_id)
            )
            .where(PaymentItem.org_id == auth.org_id, PaymentItem.batch_id == b.id)
        ).all()
    )
    exports = list(
        session.exec(
            select(PaymentExport)
            .where(PaymentExport.org_id == auth.org_id, PaymentExport.batch_id == b.id)
            .order_by(PaymentExport.export_version.desc())
        ).all()
    )
    settlements = list(
        session.exec(
            select(SettlementEvidence)
            .where(
                SettlementEvidence.org_id == auth.org_id,
                SettlementEvidence.batch_id == b.id,
            )
            .order_by(SettlementEvidence.created_at.desc())
        ).all()
    )
    return {
        "batch": {
            "id": b.id,
            "batch_number": b.batch_number,
            "currency": b.currency,
            "total_amount_paise": b.total_amount_paise,
            "status": b.status,
            "maker_user_id": b.maker_user_id,
            "checker_user_id": b.checker_user_id,
            "authorized_at": b.authorized_at.isoformat() if b.authorized_at else None,
            "exported_at": b.exported_at.isoformat() if b.exported_at else None,
        },
        "items": [
            {
                "id": it.id,
                "payable_id": it.payable_id,
                "vendor_id": it.vendor_id,
                "vendor_name": v.name,
                "authorized_bank_masked": it.authorized_bank_masked,
                "authorized_bank_ifsc": it.authorized_bank_ifsc,
                "allocated_paise": it.allocated_paise,
                "payment_reference": it.payment_reference,
                "status": it.status,
                "failure_reason": it.failure_reason,
            }
            for it, v in items
        ],
        "exports": [
            {
                "id": e.id,
                "export_version": e.export_version,
                "format_code": e.format_code,
                "sha256_checksum": e.sha256_checksum,
                "created_at": e.created_at.isoformat(),
            }
            for e in exports
        ],
        "settlements": [
            {
                "id": s.id,
                "payment_item_id": s.payment_item_id,
                "settlement_date": s.settlement_date.isoformat(),
                "utr_reference": s.utr_reference,
                "confirmed_amount_paise": s.confirmed_amount_paise,
                "status": s.status,
                "journal_id": s.journal_id,
            }
            for s in settlements
        ],
    }


@router.post("/payments/{batch_id}/submit")
def submit_batch_route(
    batch_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    b = submit_payment_batch(
        session, org_id=auth.org_id, batch_id=batch_id, actor_user_id=auth.user_id
    )
    bid = b.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(PaymentBatch).where(PaymentBatch.org_id == auth.org_id, PaymentBatch.id == bid)
    ).one()
    return {"id": fresh.id, "status": fresh.status}


@router.post("/payments/{batch_id}/authorize")
def authorize_batch_route(
    batch_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    b = authorize_payment_batch(
        session, org_id=auth.org_id, batch_id=batch_id, checker_user_id=auth.user_id
    )
    bid = b.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(PaymentBatch).where(PaymentBatch.org_id == auth.org_id, PaymentBatch.id == bid)
    ).one()
    return {"id": fresh.id, "status": fresh.status, "checker_user_id": fresh.checker_user_id}


@router.post("/payments/{batch_id}/export")
def export_batch_route(
    batch_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    exp, repeat_warn = export_payment_batch_csv(
        session, org_id=auth.org_id, batch_id=batch_id, actor_user_id=auth.user_id
    )
    eid = exp.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(PaymentExport).where(PaymentExport.org_id == auth.org_id, PaymentExport.id == eid)
    ).one()
    return {
        "export_id": fresh.id,
        "export_version": fresh.export_version,
        "format_code": fresh.format_code,
        "sha256_checksum": fresh.sha256_checksum,
        "repeat_export_warning": repeat_warn,
        "csv_content": fresh.file_content_csv,
    }


@router.get("/payments/{batch_id}/exports/{export_id}.csv")
def download_export_csv(
    batch_id: str,
    export_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> Response:
    exp = session.exec(
        select(PaymentExport).where(
            PaymentExport.org_id == auth.org_id,
            PaymentExport.batch_id == batch_id,
            PaymentExport.id == export_id,
        )
    ).first()
    if exp is None:
        raise AppError(404, "EXPORT_NOT_FOUND", "Payment export not found.")
    return Response(
        content=exp.file_content_csv,
        media_type="text/csv",
        headers={
            "Content-Disposition": (
                f'attachment; filename="payment-batch-{batch_id}-v{exp.export_version}.csv"'
            )
        },
    )


@router.post("/payments/{batch_id}/cancel")
def cancel_batch_route(
    batch_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    b = cancel_payment_batch(
        session, org_id=auth.org_id, batch_id=batch_id, actor_user_id=auth.user_id
    )
    bid = b.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(PaymentBatch).where(PaymentBatch.org_id == auth.org_id, PaymentBatch.id == bid)
    ).one()
    return {"id": fresh.id, "status": fresh.status}


@router.post("/payments/{batch_id}/settlements")
def record_settlement_route(
    batch_id: str,
    body: SettlementIn,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    ev = record_settlement_evidence(
        session,
        org_id=auth.org_id,
        batch_id=batch_id,
        payment_item_id=body.payment_item_id,
        verifier_user_id=auth.user_id,
        settlement_date=body.settlement_date,
        utr_reference=body.utr_reference,
        confirmed_amount_paise=body.confirmed_amount_paise,
        period_id=body.period_id,
        status=body.status,
        evidence_note=body.evidence_note,
        evidence_document_id=body.evidence_document_id,
        evidence_type=body.evidence_type,
    )
    eid = ev.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(SettlementEvidence).where(
            SettlementEvidence.org_id == auth.org_id, SettlementEvidence.id == eid
        )
    ).one()
    return {
        "id": fresh.id,
        "status": fresh.status,
        "journal_id": fresh.journal_id,
        "confirmed_amount_paise": fresh.confirmed_amount_paise,
    }


@router.post("/payments/settlements/{evidence_id}/reverse")
def reverse_settlement_route(
    evidence_id: str,
    body: ReverseSettlementIn,
    auth: Annotated[AuthContext, Depends(require_roles(*ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    ev = reverse_settled_payment(
        session,
        org_id=auth.org_id,
        evidence_id=evidence_id,
        actor_user_id=auth.user_id,
        reversal_date=body.reversal_date,
        period_id=body.period_id,
        reason=body.reason,
    )
    eid = ev.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(SettlementEvidence).where(
            SettlementEvidence.org_id == auth.org_id, SettlementEvidence.id == eid
        )
    ).one()
    return {"id": fresh.id, "status": fresh.status}
