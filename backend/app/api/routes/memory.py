from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select

from app.core.auth import (
    AuthContext,
    get_current_auth,
    get_tenant_session,
    require_csrf,
    require_roles,
)
from app.core.config import Settings, get_settings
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
from app.services.memory import (
    get_tenant_bank_id,
    process_single_operation,
    retry_memory_operation,
)
from app.services.seed import seed_demo_data

router = APIRouter(tags=["memory-and-overview"])


def get_hindsight_adapter(settings: Annotated[Settings, Depends(get_settings)]) -> HindsightAdapter:
    return HindsightAdapter(settings)


@router.get("/memory/operations")
def list_memory_operations(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    stmt = select(MemoryOperation).where(MemoryOperation.org_id == auth.org_id)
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
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    hindsight: Annotated[HindsightAdapter, Depends(get_hindsight_adapter)],
):
    op = session.exec(
        select(MemoryOperation).where(
            MemoryOperation.id == op_id, MemoryOperation.org_id == auth.org_id
        )
    ).first()
    if op is None:
        raise AppError(404, "OPERATION_NOT_FOUND", f"Memory operation {op_id} not found.")
    if op.status in {"pending", "processing"}:
        op = process_single_operation(session, hindsight, op)
    return op.model_dump()


@router.post("/memory/operations/{op_id}/retry", dependencies=[Depends(require_csrf)])
def retry_operation(
    op_id: str,
    auth: Annotated[
        AuthContext,
        Depends(require_roles("AP_ANALYST", "AP_LEAD", "CONTROLLER", "FINANCE_ADMIN")),
    ],
    session: Annotated[Session, Depends(get_tenant_session)],
    hindsight: Annotated[HindsightAdapter, Depends(get_hindsight_adapter)],
):
    op = session.exec(
        select(MemoryOperation).where(
            MemoryOperation.id == op_id, MemoryOperation.org_id == auth.org_id
        )
    ).first()
    if op is None:
        raise AppError(404, "OPERATION_NOT_FOUND", f"Memory operation {op_id} not found.")
    updated = retry_memory_operation(session, hindsight, op)
    return updated.model_dump()


@router.get("/memory/search")
def search_memory(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    hindsight: Annotated[HindsightAdapter, Depends(get_hindsight_adapter)],
    query: str = Query(min_length=2),
    vendor_id: str | None = Query(default=None),
    exception_type: str | None = Query(default=None),
):
    bank_id = get_tenant_bank_id(session, auth.org_id)
    recall = hindsight.recall_for_exception(
        bank_id=bank_id,
        query=query,
        vendor_id=vendor_id or "",
        exception_type=exception_type or "",
        current_policy_version="POL-2026-Q4",
    )
    local_ops = session.exec(
        select(MemoryOperation)
        .where(MemoryOperation.org_id == auth.org_id)
        .order_by(MemoryOperation.updated_at.desc())
        .limit(20)
    ).all()
    return {
        "hindsight_results": [item.__dict__ for item in recall.items],
        "hindsight_degraded": recall.degraded,
        "hindsight_error": recall.error,
        "local_operations": [op.model_dump() for op in local_ops],
    }


@router.get("/overview")
def get_overview(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    cases = session.exec(
        select(ExceptionCase).where(
            ExceptionCase.org_id == auth.org_id, ~ExceptionCase.is_historical_seed
        )
    ).all()
    invoices = {
        i.id: i
        for i in session.exec(select(Invoice).where(Invoice.org_id == auth.org_id)).all()
    }
    pending_ops = session.exec(
        select(MemoryOperation).where(
            MemoryOperation.org_id == auth.org_id,
            MemoryOperation.status.in_(["pending", "processing", "failed"]),
        )
    ).all()
    recent_events = session.exec(
        select(AuditEvent)
        .where(AuditEvent.org_id == auth.org_id)
        .order_by(AuditEvent.created_at.desc())
        .limit(10)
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
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    event_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
):
    stmt = select(AuditEvent).where(AuditEvent.org_id == auth.org_id)
    if event_type and event_type != "all":
        stmt = stmt.where(AuditEvent.event_type == event_type)
    events = session.exec(stmt.order_by(AuditEvent.created_at.desc()).limit(limit)).all()
    return {"items": [e.model_dump() for e in events]}


@router.post("/demo/reset", dependencies=[Depends(require_csrf)])
def reset_demo_database(
    auth: Annotated[AuthContext, Depends(require_roles("FINANCE_ADMIN"))],
    session: Annotated[Session, Depends(get_tenant_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    if not settings.demo_reset_enabled or auth.org_id != "org-demo-acme":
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
