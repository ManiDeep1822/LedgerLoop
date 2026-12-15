from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select

from app.core.config import Settings, get_settings
from app.core.database import get_session
from app.core.errors import AppError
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
    Proposal,
    PurchaseOrder,
    Vendor,
)
from app.services.memory import process_single_operation, retry_memory_operation
from app.services.seed import seed_demo_data

router = APIRouter(tags=["memory-and-overview"])


def get_hindsight_adapter(settings: Annotated[Settings, Depends(get_settings)]) -> HindsightAdapter:
    return HindsightAdapter(settings)


@router.get("/memory/operations")
def list_memory_operations(
    session: Annotated[Session, Depends(get_session)],
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    stmt = select(MemoryOperation)
    if status and status != "all":
        stmt = stmt.where(MemoryOperation.status == status)
    ops = session.exec(stmt.order_by(MemoryOperation.updated_at.desc())).all()
    total = len(ops)
    start = (page - 1) * page_size
    return {
        "items": [o.model_dump() for o in ops[start : start + page_size]],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/memory/operations/{op_id}")
def get_memory_operation(
    op_id: str,
    session: Annotated[Session, Depends(get_session)],
    hindsight: Annotated[HindsightAdapter, Depends(get_hindsight_adapter)],
):
    op = session.get(MemoryOperation, op_id)
    if op is None:
        raise AppError(404, "OPERATION_NOT_FOUND", f"Memory operation {op_id} not found.")
    if op.status in {"pending", "processing"}:
        op = process_single_operation(session, hindsight, op)
    return op.model_dump()


@router.post("/memory/operations/{op_id}/retry")
def retry_operation(
    op_id: str,
    session: Annotated[Session, Depends(get_session)],
    hindsight: Annotated[HindsightAdapter, Depends(get_hindsight_adapter)],
):
    op = session.get(MemoryOperation, op_id)
    if op is None:
        raise AppError(404, "OPERATION_NOT_FOUND", f"Memory operation {op_id} not found.")
    updated = retry_memory_operation(session, hindsight, op)
    return updated.model_dump()


@router.get("/memory/search")
def search_memory(
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    hindsight: Annotated[HindsightAdapter, Depends(get_hindsight_adapter)],
    query: str = Query(min_length=2),
    vendor_id: str | None = Query(default=None),
    exception_type: str | None = Query(default=None),
):
    recall = hindsight.recall_for_exception(
        bank_id=settings.hindsight_demo_bank,
        query=query,
        vendor_id=vendor_id or "",
        exception_type=exception_type or "",
        current_policy_version="POL-2026-Q4",
    )
    local_ops = session.exec(
        select(MemoryOperation).order_by(MemoryOperation.updated_at.desc()).limit(20)
    ).all()
    return {
        "hindsight_results": [item.__dict__ for item in recall.items],
        "hindsight_degraded": recall.degraded,
        "hindsight_error": recall.error,
        "local_operations": [op.model_dump() for op in local_ops],
    }


@router.get("/overview")
def get_overview(session: Annotated[Session, Depends(get_session)]):
    cases = session.exec(select(ExceptionCase).where(~ExceptionCase.is_historical_seed)).all()
    invoices = {i.id: i for i in session.exec(select(Invoice)).all()}
    pending_ops = session.exec(
        select(MemoryOperation).where(
            MemoryOperation.status.in_(["pending", "processing", "failed"])
        )
    ).all()
    recent_events = session.exec(
        select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(10)
    ).all()

    open_cases = [c for c in cases if c.status != "resolved"]
    urgent_cases = [c for c in open_cases if c.severity == "high"]
    resolved_cases = [c for c in cases if c.status == "resolved"]
    total_under_review_paise = sum(
        invoices[c.invoice_id].total_paise for c in open_cases if c.invoice_id in invoices
    )

    by_type: dict[str, int] = {}
    for c in cases:
        by_type[c.primary_type] = by_type.get(c.primary_type, 0) + 1

    return {
        "kpis": {
            "open_exceptions": len(open_cases),
            "total_under_review_paise": total_under_review_paise,
            "urgent_cases": len(urgent_cases),
            "resolved_cases": len(resolved_cases),
            "pending_memory_sync": len(pending_ops),
        },
        "category_breakdown": [
            {"type": k, "count": v} for k, v in sorted(by_type.items(), key=lambda x: -x[1])
        ],
        "recent_activity": [e.model_dump() for e in recent_events],
    }


@router.get("/activity")
def get_activity(
    session: Annotated[Session, Depends(get_session)],
    event_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
):
    stmt = select(AuditEvent)
    if event_type and event_type != "all":
        stmt = stmt.where(AuditEvent.event_type == event_type)
    events = session.exec(stmt.order_by(AuditEvent.created_at.desc()).limit(limit)).all()
    return {"items": [e.model_dump() for e in events]}


@router.post("/demo/reset")
def reset_demo_database(
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    if not settings.demo_reset_enabled:
        raise AppError(
            403,
            "DEMO_RESET_DISABLED",
            "Synthetic demo reset is disabled in this environment.",
        )
    for model in (
        MemoryOperation,
        AuditEvent,
        Decision,
        Proposal,
        ExceptionCase,
        InvoiceItem,
        Invoice,
        GRNItem,
        GoodsReceiptNote,
        POItem,
        PurchaseOrder,
        Vendor,
    ):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()
    summary = seed_demo_data(session, seed=42)
    return {"reset": True, "summary": summary}
