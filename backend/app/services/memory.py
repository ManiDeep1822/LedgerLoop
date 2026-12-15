import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.core.tenant import set_tenant_context
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import (
    AuditEvent,
    Decision,
    ExceptionCase,
    MemoryBankMapping,
    MemoryOperation,
    Vendor,
)


def get_tenant_bank_id(session: Session, org_id: str) -> str:
    """Server-derived per-tenant Hindsight bank ID; never shared across orgs."""
    mapping = session.exec(
        select(MemoryBankMapping).where(MemoryBankMapping.org_id == org_id)
    ).first()
    if mapping is not None:
        return mapping.bank_id
    bank_id = f"ledgerloop-prod-{org_id.lower()}"
    mapping = MemoryBankMapping(
        id=f"mbm-{uuid.uuid4().hex[:10]}",
        org_id=org_id,
        bank_id=bank_id,
    )
    session.add(mapping)
    session.commit()
    return bank_id


def _build_retention_document(
    *,
    case: ExceptionCase,
    vendor: Vendor,
    decision: Decision,
) -> tuple[str, list[str], dict[str, str]]:
    content = (
        f"Verified AP Resolution | Case {case.id} | Vendor {vendor.name} ({vendor.id}) | "
        f"Exception Type: {case.primary_type} | Policy: {decision.policy_version} | "
        f"Human Decision: {decision.action} | Reason: {decision.reason} | "
        f"Outcome: {decision.verified_outcome or 'recorded'}"
    )
    tags = [
        f"vendor:{vendor.id}",
        f"type:{case.primary_type}",
        f"policy:{decision.policy_version}",
        f"action:{decision.action}",
    ]
    metadata = {
        "case_id": case.id,
        "vendor_id": vendor.id,
        "exception_type": case.primary_type,
        "decision_action": decision.action,
        "policy_version": decision.policy_version,
        "date": decision.created_at.date().isoformat(),
        "verified_outcome": decision.verified_outcome or "recorded",
        "reviewer_id": decision.reviewer_id,
    }
    return content, tags, metadata


def process_single_operation(
    session: Session,
    adapter: HindsightAdapter,
    op: MemoryOperation,
) -> MemoryOperation:
    """Process or poll a single transactional outbox MemoryOperation with tenant context."""
    if op.status == "synchronized":
        return op

    set_tenant_context(session, op.org_id)
    now = datetime.now(UTC)
    if op.status == "processing" and op.provider_operation_id:
        poll = adapter.operation_status(
            bank_id=op.bank_id, operation_id=op.provider_operation_id
        )
        op.status = poll.status
        op.last_error = poll.error
        op.updated_at = now
        if op.status == "synchronized":
            session.add(
                AuditEvent(
                    id=f"AUD-SYNC-{uuid.uuid4().hex[:8]}",
                    org_id=op.org_id,
                    case_id=op.case_id,
                    event_type="memory_synchronized",
                    actor="outbox_worker",
                    payload_json={"operation_id": op.id, "bank_id": op.bank_id},
                )
            )
        op_org_id = op.org_id
        session.add(op)
        session.commit()
        set_tenant_context(session, op_org_id)
        session.refresh(op)
        return op

    decision = session.get(Decision, op.decision_id)
    case = session.get(ExceptionCase, op.case_id)
    vendor = session.get(Vendor, case.vendor_id) if case else None
    if decision is None or case is None or vendor is None:
        op.status = "failed"
        op.last_error = "Missing decision, case, or vendor record."
        op.updated_at = now
        session.add(op)
        session.commit()
        return op

    content, tags, metadata = _build_retention_document(
        case=case, vendor=vendor, decision=decision
    )
    adapter.bootstrap_bank(op.bank_id)
    res = adapter.retain_resolution(
        bank_id=op.bank_id,
        document_id=op.document_id,
        content=content,
        tags=tags,
        metadata=metadata,
        retain_async=True,
    )
    op.provider_operation_id = res.operation_id
    op.status = res.status
    op.last_error = res.error
    op.updated_at = now
    if res.status == "failed":
        op.retry_count += 1
        event_type = "memory_sync_failed"
    elif res.status == "synchronized":
        event_type = "memory_synchronized"
    else:
        event_type = "memory_retention_requested"

    session.add(
        AuditEvent(
            id=f"AUD-MEM-{uuid.uuid4().hex[:8]}",
            org_id=op.org_id,
            case_id=op.case_id,
            event_type=event_type,
            actor="outbox_worker",
            payload_json={
                "operation_id": op.id,
                "status": op.status,
                "provider_operation_id": op.provider_operation_id,
            },
        )
    )
    session.add(op)
    op_org_id = op.org_id
    session.commit()
    set_tenant_context(session, op_org_id)
    session.refresh(op)
    return op


def process_pending_memory_operations(
    session: Session,
    adapter: HindsightAdapter,
    limit: int = 20,
) -> list[MemoryOperation]:
    """Resume pending or processing outbox writes (safe across restarts)."""
    ops = session.exec(
        select(MemoryOperation)
        .where(MemoryOperation.status.in_(["pending", "processing"]))
        .order_by(MemoryOperation.created_at)
        .limit(limit)
    ).all()
    return [process_single_operation(session, adapter, op) for op in ops]


def retry_memory_operation(
    session: Session,
    adapter: HindsightAdapter,
    op: MemoryOperation,
) -> MemoryOperation:
    """Controlled retry of a failed outbox operation."""
    if op.status == "synchronized":
        return op
    op.status = "pending"
    op.last_error = None
    op_org_id = op.org_id
    session.add(op)
    session.commit()
    set_tenant_context(session, op_org_id)
    session.refresh(op)
    return process_single_operation(session, adapter, op)
