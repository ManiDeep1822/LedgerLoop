import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.core.errors import AppError
from app.core.tenant import set_tenant_context
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import (
    AuditEvent,
    Decision,
    ExceptionCase,
    Invoice,
    MemoryOperation,
    Policy,
    Reviewer,
    Vendor,
)
from app.services.memory import process_single_operation
from app.services.policy_gate import ALLOWED_ACTIONS


def _status_for_action(action: str) -> str:
    if action in {"recommend_approve", "reject_duplicate"}:
        return "resolved"
    if action == "request_information":
        return "awaiting_information"
    if action == "escalate":
        return "escalated"
    return "under_review"


def record_human_decision(
    *,
    session: Session,
    case_id: str,
    proposal_id: str | None,
    action: str,
    reason: str,
    expected_version: int,
    idempotency_key: str,
    bank_id: str,
    hindsight: HindsightAdapter,
    org_id: str = "org-demo-acme",
    reviewer_id: str = "REV-PN",
    reviewer_name: str = "Priya Nair",
    reviewer_limit_paise: int | None = None,
) -> tuple[Decision, MemoryOperation, ExceptionCase]:
    """Atomically record human decision, audit event, and pending Hindsight outbox."""
    if action not in ALLOWED_ACTIONS:
        raise AppError(422, "INVALID_ACTION", f"Unsupported action '{action}'.")
    clean_reason = reason.strip()
    if len(clean_reason) < 5:
        raise AppError(
            422,
            "REASON_REQUIRED",
            "A meaningful explanation (at least 5 characters) is required.",
        )
    if not idempotency_key.strip():
        raise AppError(400, "MISSING_IDEMPOTENCY_KEY", "Idempotency-Key header is required.")

    existing_decision = session.exec(
        select(Decision).where(
            Decision.org_id == org_id, Decision.idempotency_key == idempotency_key
        )
    ).first()
    if existing_decision is not None:
        if existing_decision.case_id != case_id:
            raise AppError(
                409,
                "IDEMPOTENCY_CONFLICT",
                "Idempotency-Key already used for a different case.",
            )
        existing_op = session.exec(
            select(MemoryOperation).where(MemoryOperation.decision_id == existing_decision.id)
        ).first()
        case = session.get(ExceptionCase, case_id)
        if existing_op is None or case is None:
            raise AppError(500, "INCOMPLETE_IDEMPOTENT_STATE", "Stored decision state incomplete.")
        return existing_decision, existing_op, case

    case = session.exec(
        select(ExceptionCase).where(ExceptionCase.id == case_id, ExceptionCase.org_id == org_id)
    ).first()
    if case is None:
        raise AppError(404, "CASE_NOT_FOUND", f"Exception case {case_id} not found.")
    if case.version != expected_version:
        raise AppError(
            409,
            "CASE_VERSION_CONFLICT",
            "This case changed. Refresh and review again.",
        )

    policy = session.exec(
        select(Policy).where(Policy.is_current, Policy.org_id == org_id)
    ).first()
    reviewer = session.get(Reviewer, reviewer_id)
    limit_paise = (
        reviewer_limit_paise
        if reviewer_limit_paise is not None
        else (reviewer.approval_limit_paise if reviewer else 5000000)
    )
    vendor = session.exec(
        select(Vendor).where(Vendor.id == case.vendor_id, Vendor.org_id == org_id)
    ).first()
    invoice = session.exec(
        select(Invoice).where(Invoice.id == case.invoice_id, Invoice.org_id == org_id)
    ).first()
    if policy is None or vendor is None or invoice is None:
        raise AppError(500, "MISSING_DOMAIN_RECORDS", "Required domain records missing.")

    if action == "recommend_approve":
        if not vendor.active or vendor.registration_status != "registered":
            raise AppError(
                422,
                "POLICY_BLOCKED",
                "Unregistered or inactive vendors cannot be approved under current policy.",
            )
        if invoice.total_paise > limit_paise:
            raise AppError(
                422,
                "AUTHORIZATION_LIMIT_EXCEEDED",
                "Invoice total exceeds reviewer authorization limit; escalate instead.",
            )

    now = datetime.now(UTC)
    decision = Decision(
        id=f"DEC-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        case_id=case.id,
        proposal_id=proposal_id,
        reviewer_id=reviewer_id,
        policy_version=policy.version,
        action=action,
        reason=clean_reason,
        verified_outcome="human_verified",
        idempotency_key=idempotency_key,
        created_at=now,
    )
    op = MemoryOperation(
        id=f"MOP-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        decision_id=decision.id,
        case_id=case.id,
        bank_id=bank_id,
        document_id=case.id,
        status="pending",
        created_at=now,
        updated_at=now,
    )
    case.status = _status_for_action(action)
    case.version += 1
    case.updated_at = now

    audit = AuditEvent(
        id=f"AUD-DEC-{uuid.uuid4().hex[:8]}",
        org_id=org_id,
        case_id=case.id,
        event_type="human_decision_recorded",
        actor=reviewer_name,
        payload_json={
            "decision_id": decision.id,
            "proposal_id": proposal_id,
            "action": action,
            "policy_version": policy.version,
        },
        created_at=now,
    )

    session.add(decision)
    session.flush()
    session.add(op)
    session.add(case)
    session.add(audit)
    org_id = case.org_id
    session.commit()
    set_tenant_context(session, org_id)
    session.refresh(decision)
    session.refresh(op)
    session.refresh(case)

    # Best-effort immediate outbox dispatch; failures stay safely persisted in Postgres/SQLite
    op = process_single_operation(session, hindsight, op)
    set_tenant_context(session, org_id)
    session.refresh(decision)
    session.refresh(case)
    return decision, op, case
