import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel
from sqlmodel import Session, select

from app.core.config import Settings, get_settings
from app.core.database import get_session
from app.core.errors import AppError
from app.integrations.groq_client import GroqAdapter
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import (
    AuditEvent,
    Decision,
    ExceptionCase,
    GoodsReceiptNote,
    GRNItem,
    Invoice,
    InvoiceItem,
    MemoryOperation,
    POItem,
    Policy,
    Proposal,
    PurchaseOrder,
    Vendor,
)
from app.services.decisions import record_human_decision
from app.services.matcher import match_invoice_three_way, normalize_invoice_number
from app.services.resolver import generate_case_proposal

router = APIRouter(prefix="/exceptions", tags=["exceptions"])


def get_hindsight_adapter(settings: Annotated[Settings, Depends(get_settings)]) -> HindsightAdapter:
    return HindsightAdapter(settings)


def get_groq_adapter(settings: Annotated[Settings, Depends(get_settings)]) -> GroqAdapter:
    return GroqAdapter(settings)


class ProposeRequest(BaseModel):
    memory_mode: str = "on"
    expected_version: int | None = None


class DecisionRequest(BaseModel):
    proposal_id: str | None = None
    action: str
    reason: str
    expected_version: int


class CreateExceptionRequest(BaseModel):
    vendor_id: str
    invoice_number: str
    po_id: str | None = None
    qty: int = 100
    unit_price_paise: int
    extra_charge_paise: int = 0
    tax_paise: int = 0
    due_in_days: int = 15


@router.get("")
def list_exceptions(
    session: Annotated[Session, Depends(get_session)],
    status: str | None = Query(default=None),
    vendor_id: str | None = Query(default=None),
    primary_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    search: str | None = Query(default=None),
    sort_by: str = Query(default="updated_at"),
    sort_dir: str = Query(default="desc"),
    include_historical: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=100),
):
    stmt = select(ExceptionCase)
    if not include_historical:
        stmt = stmt.where(~ExceptionCase.is_historical_seed)
    if status and status != "all":
        stmt = stmt.where(ExceptionCase.status == status)
    if vendor_id and vendor_id != "all":
        stmt = stmt.where(ExceptionCase.vendor_id == vendor_id)
    if primary_type and primary_type != "all":
        stmt = stmt.where(ExceptionCase.primary_type == primary_type)
    if severity and severity != "all":
        stmt = stmt.where(ExceptionCase.severity == severity)

    cases = session.exec(stmt.order_by(ExceptionCase.updated_at.desc())).all()
    vendors = {v.id: v for v in session.exec(select(Vendor)).all()}
    invoices = {i.id: i for i in session.exec(select(Invoice)).all()}

    rows = []
    q = search.strip().lower() if search else ""
    for c in cases:
        v = vendors.get(c.vendor_id)
        inv = invoices.get(c.invoice_id)
        if not v or not inv:
            continue
        if (
            q
            and q not in c.id.lower()
            and q not in v.name.lower()
            and q not in inv.invoice_number.lower()
        ):
            continue
        findings = c.findings_json or []
        variance_display = str(findings[0].get("delta", "—")) if findings else "—"
        rows.append(
            {
                "id": c.id,
                "vendor_id": v.id,
                "vendor_name": v.name,
                "invoice_id": inv.id,
                "invoice_number": inv.invoice_number,
                "po_id": inv.po_id,
                "primary_type": c.primary_type,
                "severity": c.severity,
                "status": c.status,
                "total_paise": inv.total_paise,
                "variance_display": variance_display,
                "due_date": inv.due_date.isoformat(),
                "updated_at": c.updated_at.isoformat(),
                "version": c.version,
                "finding_count": len(findings),
            }
        )

    reverse = sort_dir.lower() != "asc"
    sev_rank = {"high": 3, "medium": 2, "low": 1}
    if sort_by == "total_paise":
        rows.sort(key=lambda r: r["total_paise"], reverse=reverse)
    elif sort_by == "due_date":
        rows.sort(key=lambda r: r["due_date"], reverse=reverse)
    elif sort_by == "severity":
        rows.sort(key=lambda r: sev_rank.get(r["severity"], 0), reverse=reverse)
    else:
        rows.sort(key=lambda r: r["updated_at"], reverse=reverse)

    total = len(rows)
    start = (page - 1) * page_size
    paged = rows[start : start + page_size]
    return {
        "items": paged,
        "total": total,
        "page": page,
        "page_size": page_size,
        "vendors": [{"id": v.id, "name": v.name} for v in vendors.values()],
    }


@router.post("", status_code=201)
def create_synthetic_exception(
    payload: CreateExceptionRequest,
    session: Annotated[Session, Depends(get_session)],
):
    vendor = session.get(Vendor, payload.vendor_id)
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", f"Vendor {payload.vendor_id} not found.")
    policy = session.exec(select(Policy).where(Policy.is_current)).first()
    if policy is None:
        raise AppError(500, "MISSING_POLICY", "No active policy found.")

    now = datetime.now(UTC)
    inv_id = f"INV-{uuid.uuid4().hex[:8].upper()}"
    case_id = f"EXC-{uuid.uuid4().hex[:6].upper()}"
    subtotal = payload.qty * payload.unit_price_paise + payload.extra_charge_paise
    total = subtotal + payload.tax_paise

    inv = Invoice(
        id=inv_id,
        vendor_id=vendor.id,
        po_id=payload.po_id,
        invoice_number=payload.invoice_number,
        normalized_invoice_number=normalize_invoice_number(payload.invoice_number),
        invoice_date=now,
        due_date=now + timedelta(days=payload.due_in_days),
        subtotal_paise=subtotal,
        tax_paise=payload.tax_paise,
        total_paise=total,
    )
    inv_item = InvoiceItem(
        id=f"INVI-{uuid.uuid4().hex[:8].upper()}",
        invoice_id=inv_id,
        line_ref="10",
        description="Synthetic operational line",
        qty=payload.qty,
        unit_price_paise=payload.unit_price_paise,
        extra_charge_paise=payload.extra_charge_paise,
        tax_paise=payload.tax_paise,
    )
    session.add(inv)
    session.flush()
    session.add(inv_item)

    po = session.get(PurchaseOrder, payload.po_id) if payload.po_id else None
    po_items = session.exec(select(POItem).where(POItem.po_id == po.id)).all() if po else []
    grns = (
        session.exec(select(GoodsReceiptNote).where(GoodsReceiptNote.po_id == po.id)).all()
        if po
        else []
    )
    grn_ids = [g.id for g in grns]
    grn_items = (
        session.exec(select(GRNItem).where(GRNItem.grn_id.in_(grn_ids))).all()
        if grn_ids
        else []
    )
    siblings = session.exec(select(Invoice).where(Invoice.vendor_id == vendor.id)).all()

    match_res = match_invoice_three_way(
        invoice=inv,
        invoice_items=[inv_item],
        po=po,
        po_items=list(po_items),
        grns=list(grns),
        grn_items=list(grn_items),
        sibling_invoices=list(siblings),
        policy=policy,
        now=now,
    )
    exc = ExceptionCase(
        id=case_id,
        invoice_id=inv_id,
        vendor_id=vendor.id,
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
            id=f"AUD-CRT-{uuid.uuid4().hex[:8]}",
            case_id=case_id,
            event_type="exception_created",
            actor="demo_reviewer",
            payload_json={"primary_type": match_res.primary_type},
            created_at=now,
        )
    )
    session.commit()
    return {"id": case_id, "primary_type": exc.primary_type, "status": exc.status}


@router.get("/{case_id}")
def get_exception_detail(
    case_id: str,
    session: Annotated[Session, Depends(get_session)],
):
    case = session.get(ExceptionCase, case_id)
    if case is None:
        raise AppError(404, "CASE_NOT_FOUND", f"Exception case {case_id} not found.")
    vendor = session.get(Vendor, case.vendor_id)
    invoice = session.get(Invoice, case.invoice_id)
    if vendor is None or invoice is None:
        raise AppError(500, "MISSING_DOMAIN_RECORDS", "Incomplete case records.")

    inv_items = session.exec(select(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id)).all()
    po = session.get(PurchaseOrder, invoice.po_id) if invoice.po_id else None
    po_items = session.exec(select(POItem).where(POItem.po_id == po.id)).all() if po else []
    grns = (
        session.exec(select(GoodsReceiptNote).where(GoodsReceiptNote.po_id == po.id)).all()
        if po
        else []
    )
    grn_ids = [g.id for g in grns]
    grn_items = (
        session.exec(select(GRNItem).where(GRNItem.grn_id.in_(grn_ids))).all()
        if grn_ids
        else []
    )
    policy = session.exec(select(Policy).where(Policy.is_current)).first()

    proposals = session.exec(
        select(Proposal).where(Proposal.case_id == case.id).order_by(Proposal.created_at.desc())
    ).all()
    decisions = session.exec(
        select(Decision).where(Decision.case_id == case.id).order_by(Decision.created_at.desc())
    ).all()
    operations = session.exec(
        select(MemoryOperation)
        .where(MemoryOperation.case_id == case.id)
        .order_by(MemoryOperation.updated_at.desc())
    ).all()

    return {
        "case": {
            "id": case.id,
            "primary_type": case.primary_type,
            "severity": case.severity,
            "status": case.status,
            "version": case.version,
            "findings": case.findings_json or [],
            "created_at": case.created_at.isoformat(),
            "updated_at": case.updated_at.isoformat(),
        },
        "vendor": {
            "id": vendor.id,
            "name": vendor.name,
            "registration_status": vendor.registration_status,
            "written_terms": vendor.written_terms,
            "active": vendor.active,
        },
        "invoice": {
            "id": invoice.id,
            "invoice_number": invoice.invoice_number,
            "invoice_date": invoice.invoice_date.isoformat(),
            "due_date": invoice.due_date.isoformat(),
            "subtotal_paise": invoice.subtotal_paise,
            "tax_paise": invoice.tax_paise,
            "total_paise": invoice.total_paise,
            "items": [item.model_dump() for item in inv_items],
        },
        "po": (
            {
                "id": po.id,
                "total_paise": po.total_paise,
                "items": [item.model_dump() for item in po_items],
            }
            if po
            else None
        ),
        "grn": {
            "count": len(grns),
            "items": [item.model_dump() for item in grn_items],
        },
        "policy": (
            {
                "version": policy.version,
                "rate_tolerance_bps": policy.rate_tolerance_bps,
                "extra_charge_limit_paise": policy.extra_charge_limit_paise,
                "require_grn": policy.require_grn,
            }
            if policy
            else None
        ),
        "latest_proposal": proposals[0].model_dump() if proposals else None,
        "decisions": [d.model_dump() for d in decisions],
        "latest_memory_operation": operations[0].model_dump() if operations else None,
    }


@router.post("/{case_id}/propose")
def propose_resolution(
    case_id: str,
    body: ProposeRequest,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    hindsight: Annotated[HindsightAdapter, Depends(get_hindsight_adapter)],
    groq: Annotated[GroqAdapter, Depends(get_groq_adapter)],
):
    proposal = generate_case_proposal(
        session=session,
        case_id=case_id,
        memory_mode=body.memory_mode,
        expected_version=body.expected_version,
        bank_id=settings.hindsight_demo_bank,
        hindsight=hindsight,
        groq=groq,
    )
    return proposal.model_dump()


@router.post("/{case_id}/decision")
def submit_decision(
    case_id: str,
    body: DecisionRequest,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    hindsight: Annotated[HindsightAdapter, Depends(get_hindsight_adapter)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")] = "",
):
    decision, op, case = record_human_decision(
        session=session,
        case_id=case_id,
        proposal_id=body.proposal_id,
        action=body.action,
        reason=body.reason,
        expected_version=body.expected_version,
        idempotency_key=idempotency_key,
        bank_id=settings.hindsight_demo_bank,
        hindsight=hindsight,
    )
    return {
        "decision": decision.model_dump(),
        "memory_operation": op.model_dump(),
        "case_status": case.status,
        "case_version": case.version,
    }


@router.get("/{case_id}/history")
def get_case_history(
    case_id: str,
    session: Annotated[Session, Depends(get_session)],
):
    if session.get(ExceptionCase, case_id) is None:
        raise AppError(404, "CASE_NOT_FOUND", f"Exception case {case_id} not found.")
    events = session.exec(
        select(AuditEvent)
        .where(AuditEvent.case_id == case_id)
        .order_by(AuditEvent.created_at.desc())
    ).all()
    return {"items": [e.model_dump() for e in events]}


@router.get("/{case_id}/evidence")
def get_case_evidence(
    case_id: str,
    session: Annotated[Session, Depends(get_session)],
):
    if session.get(ExceptionCase, case_id) is None:
        raise AppError(404, "CASE_NOT_FOUND", f"Exception case {case_id} not found.")
    proposals = session.exec(
        select(Proposal).where(Proposal.case_id == case_id).order_by(Proposal.created_at.desc())
    ).all()
    if not proposals:
        return {"items": []}
    return {"items": proposals[0].retrieved_evidence_json or []}


@router.post("/{case_id}/reflect")
def reflect_on_case(
    case_id: str,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    hindsight: Annotated[HindsightAdapter, Depends(get_hindsight_adapter)],
):
    case = session.get(ExceptionCase, case_id)
    if case is None:
        raise AppError(404, "CASE_NOT_FOUND", f"Exception case {case_id} not found.")
    vendor = session.get(Vendor, case.vendor_id)
    vendor_name = vendor.name if vendor else case.vendor_id
    return hindsight.reflect_why(
        bank_id=settings.hindsight_demo_bank,
        query=f"Why have {case.primary_type} exceptions occurred for {vendor_name}?",
        tags=[f"vendor:{case.vendor_id}"],
    )
