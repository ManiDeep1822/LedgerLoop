from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlmodel import Session, select

from app.core.errors import AppError
from app.models.entities import (
    ApprovalDecision,
    ApprovalInstance,
    ApprovalStep,
    ApprovalWorkflow,
    ApprovalWorkflowVersion,
    AuditEvent,
    Delegation,
    ExceptionCase,
    Invoice,
    Vendor,
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _audit(
    session: Session,
    *,
    org_id: str,
    actor: str,
    event_type: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditEvent(
            id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
            org_id=org_id,
            actor=actor,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            payload_json=payload or {},
        )
    )


def compute_invoice_material_hash(inv: Invoice, vendor: Vendor) -> str:
    raw = (
        f"{inv.vendor_id}|{inv.total_paise}|{inv.tax_paise}|{inv.currency}|"
        f"{vendor.bank_account_masked}|{vendor.bank_ifsc}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def seed_default_approval_workflow(
    session: Session,
    org_id: str,
    actor_user_id: str,
) -> ApprovalWorkflow | None:
    existing = session.exec(
        select(ApprovalWorkflow).where(ApprovalWorkflow.org_id == org_id)
    ).first()
    if existing is not None:
        return None

    wf_id = f"AWF-{uuid.uuid4().hex[:10].upper()}"
    wfv_id = f"AWFV-{uuid.uuid4().hex[:10].upper()}"
    wf = ApprovalWorkflow(
        id=wf_id,
        org_id=org_id,
        name="Standard AP Approval Policy",
        description="Sequential AP_LEAD -> CONTROLLER approval for supplier invoices.",
        active_version_id=wfv_id,
        is_active=True,
    )
    session.add(wf)
    session.flush()

    wfv = ApprovalWorkflowVersion(
        id=wfv_id,
        org_id=org_id,
        workflow_id=wf.id,
        version_number=1,
        status="active",
        min_amount_paise=0,
        max_amount_paise=None,
        department="any",
        cost_center="any",
        require_maker_checker=True,
        created_by_user_id=actor_user_id,
        activated_at=_utc_now(),
    )
    session.add(wfv)
    session.flush()

    session.add(
        ApprovalStep(
            id=f"ASTP-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            workflow_version_id=wfv.id,
            step_order=1,
            required_role="AP_LEAD",
            min_amount_paise=0,
            sla_hours=48,
            escalate_to_role="CONTROLLER",
        )
    )
    session.add(
        ApprovalStep(
            id=f"ASTP-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            workflow_version_id=wfv.id,
            step_order=2,
            required_role="CONTROLLER",
            min_amount_paise=5000000,  # Rs 50,000+ requires Controller sign-off
            sla_hours=24,
            escalate_to_role="FINANCE_ADMIN",
        )
    )
    return wf


def create_workflow_with_version(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    name: str,
    description: str,
    min_amount_paise: int,
    max_amount_paise: int | None,
    department: str,
    cost_center: str,
    require_maker_checker: bool,
    steps: list[dict[str, Any]],
    activate_immediately: bool = True,
) -> tuple[ApprovalWorkflow, ApprovalWorkflowVersion]:
    if not steps:
        raise AppError(422, "EMPTY_WORKFLOW_STEPS", "At least one approval step is required.")

    wf = session.exec(
        select(ApprovalWorkflow).where(
            ApprovalWorkflow.org_id == org_id, ApprovalWorkflow.name == name.strip()
        )
    ).first()
    if wf is None:
        wf = ApprovalWorkflow(
            id=f"AWF-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            name=name.strip(),
            description=description.strip(),
            is_active=True,
        )
        session.add(wf)
        session.flush()

    existing_vers = session.exec(
        select(ApprovalWorkflowVersion).where(
            ApprovalWorkflowVersion.org_id == org_id,
            ApprovalWorkflowVersion.workflow_id == wf.id,
        )
    ).all()
    next_ver = max((v.version_number for v in existing_vers), default=0) + 1

    if activate_immediately:
        for old in existing_vers:
            if old.status == "active":
                old.status = "superseded"
                session.add(old)
        session.flush()

    wfv = ApprovalWorkflowVersion(
        id=f"AWFV-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        workflow_id=wf.id,
        version_number=next_ver,
        status="active" if activate_immediately else "draft",
        min_amount_paise=min_amount_paise,
        max_amount_paise=max_amount_paise,
        department=department.strip() or "any",
        cost_center=cost_center.strip() or "any",
        require_maker_checker=require_maker_checker,
        created_by_user_id=actor_user_id,
        activated_at=_utc_now() if activate_immediately else None,
    )
    session.add(wfv)
    session.flush()

    for idx, st in enumerate(sorted(steps, key=lambda s: int(s.get("step_order", 1))), start=1):
        session.add(
            ApprovalStep(
                id=f"ASTP-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                workflow_version_id=wfv.id,
                step_order=idx,
                required_role=str(st["required_role"]),
                min_amount_paise=int(st.get("min_amount_paise", 0)),
                sla_hours=int(st.get("sla_hours", 48)),
                escalate_to_role=str(st.get("escalate_to_role", "FINANCE_ADMIN")),
            )
        )

    if activate_immediately:
        wf.active_version_id = wfv.id
        session.add(wf)

    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="approval_workflow.version_created",
        entity_type="approval_workflow_version",
        entity_id=wfv.id,
        payload={"workflow_id": wf.id, "version_number": next_ver, "status": wfv.status},
    )
    return wf, wfv


def create_delegation(
    session: Session,
    *,
    org_id: str,
    delegator_user_id: str,
    delegate_user_id: str,
    role_scope: str,
    valid_from: date,
    valid_to: date,
) -> Delegation:
    if delegator_user_id == delegate_user_id:
        raise AppError(422, "INVALID_DELEGATION", "Cannot delegate approval authority to yourself.")
    if valid_to < valid_from:
        raise AppError(422, "INVALID_DELEGATION_DATES", "valid_to cannot precede valid_from.")
    d = Delegation(
        id=f"DEL-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        delegator_user_id=delegator_user_id,
        delegate_user_id=delegate_user_id,
        role_scope=role_scope,
        valid_from=valid_from,
        valid_to=valid_to,
        active=True,
    )
    session.add(d)
    _audit(
        session,
        org_id=org_id,
        actor=delegator_user_id,
        event_type="approval.delegation_created",
        entity_type="delegation",
        entity_id=d.id,
        payload={"delegate_user_id": delegate_user_id, "role_scope": role_scope},
    )
    return d


def _select_workflow_version(
    session: Session,
    org_id: str,
    inv: Invoice,
) -> ApprovalWorkflowVersion:
    versions = session.exec(
        select(ApprovalWorkflowVersion).where(
            ApprovalWorkflowVersion.org_id == org_id,
            ApprovalWorkflowVersion.status == "active",
        )
    ).all()
    if not versions:
        raise AppError(
            422,
            "NO_ACTIVE_APPROVAL_WORKFLOW",
            "No active approval workflow version configured for organization.",
        )

    def _matches(v: ApprovalWorkflowVersion) -> bool:
        amt_ok = v.min_amount_paise <= inv.total_paise and (
            v.max_amount_paise is None or inv.total_paise <= v.max_amount_paise
        )
        dept_ok = v.department in {"any", inv.department}
        cc_ok = v.cost_center in {"any", inv.cost_center}
        return amt_ok and dept_ok and cc_ok

    matched = [v for v in versions if _matches(v)]
    if not matched:
        raise AppError(
            422,
            "NO_MATCHING_WORKFLOW_RULE",
            f"No active workflow version matches amount {inv.total_paise} / dept {inv.department}.",
        )
    # Prefer most specific department/cost-center match, then highest min_amount_paise
    matched.sort(
        key=lambda v: (
            v.department != "any",
            v.cost_center != "any",
            v.min_amount_paise,
        ),
        reverse=True,
    )
    return matched[0]


def submit_invoice_for_approval(
    session: Session,
    *,
    org_id: str,
    invoice_id: str,
    actor_user_id: str,
) -> ApprovalInstance:
    inv = session.exec(
        select(Invoice).where(Invoice.org_id == org_id, Invoice.id == invoice_id).with_for_update()
    ).first()
    if inv is None:
        raise AppError(404, "INVOICE_NOT_FOUND", "Invoice not found.")
    if inv.verification_status != "verified":
        raise AppError(409, "INVOICE_NOT_VERIFIED", "Invoice document must be verified first.")

    open_exc = session.exec(
        select(ExceptionCase).where(
            ExceptionCase.org_id == org_id,
            ExceptionCase.invoice_id == inv.id,
            ExceptionCase.status != "resolved",
        )
    ).first()
    if open_exc is not None:
        inv.exception_status = "open"
        session.add(inv)
        raise AppError(
            409,
            "OPEN_EXCEPTION_EXISTS",
            f"Resolve exception {open_exc.id} before submitting invoice for approval.",
        )

    existing_pending = session.exec(
        select(ApprovalInstance).where(
            ApprovalInstance.org_id == org_id,
            ApprovalInstance.invoice_id == inv.id,
            ApprovalInstance.status == "pending",
        )
    ).first()
    if existing_pending is not None:
        return existing_pending

    vendor = session.exec(
        select(Vendor).where(Vendor.org_id == org_id, Vendor.id == inv.vendor_id)
    ).one()
    wfv = _select_workflow_version(session, org_id, inv)

    steps = sorted(
        session.exec(
            select(ApprovalStep).where(
                ApprovalStep.org_id == org_id,
                ApprovalStep.workflow_version_id == wfv.id,
                ApprovalStep.min_amount_paise <= inv.total_paise,
            )
        ).all(),
        key=lambda s: s.step_order,
    )
    if not steps:
        raise AppError(422, "NO_APPLICABLE_STEPS", "No approval steps match this invoice amount.")

    first_step = steps[0]
    ins = ApprovalInstance(
        id=f"AINS-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        invoice_id=inv.id,
        workflow_version_id=wfv.id,
        current_step_order=first_step.step_order,
        status="pending",
        material_hash=compute_invoice_material_hash(inv, vendor),
        submitted_by_user_id=actor_user_id,
        deadline_at=_utc_now() + timedelta(hours=first_step.sla_hours),
    )
    session.add(ins)
    inv.approval_status = "pending"
    inv.exception_status = "resolved"
    session.add(inv)

    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="approval.submitted",
        entity_type="approval_instance",
        entity_id=ins.id,
        payload={"invoice_id": inv.id, "workflow_version_id": wfv.id},
    )
    return ins


def decide_approval_step(
    session: Session,
    *,
    org_id: str,
    instance_id: str,
    actor_user_id: str,
    actor_role: str,
    decision: str,
    comment: str = "",
) -> ApprovalInstance:
    if decision not in {"approved", "rejected"}:
        raise AppError(422, "INVALID_DECISION", "Decision must be approved or rejected.")

    ins = session.exec(
        select(ApprovalInstance)
        .where(ApprovalInstance.org_id == org_id, ApprovalInstance.id == instance_id)
        .with_for_update()
    ).first()
    if ins is None:
        raise AppError(404, "APPROVAL_INSTANCE_NOT_FOUND", "Approval instance not found.")
    if ins.status not in {"pending", "escalated"}:
        raise AppError(409, "APPROVAL_NOT_PENDING", f"Approval instance is {ins.status}.")

    inv = session.exec(
        select(Invoice)
        .where(Invoice.org_id == org_id, Invoice.id == ins.invoice_id)
        .with_for_update()
    ).one()
    vendor = session.exec(
        select(Vendor).where(Vendor.org_id == org_id, Vendor.id == inv.vendor_id)
    ).one()
    wfv = session.exec(
        select(ApprovalWorkflowVersion).where(
            ApprovalWorkflowVersion.org_id == org_id,
            ApprovalWorkflowVersion.id == ins.workflow_version_id,
        )
    ).one()

    # Invalidate approval if material invoice or vendor payment attributes changed
    current_hash = compute_invoice_material_hash(inv, vendor)
    if current_hash != ins.material_hash:
        ins.status = "invalidated"
        inv.approval_status = "invalidated"
        session.add(ins)
        session.add(inv)
        session.flush()
        raise AppError(
            409,
            "APPROVAL_INVALIDATED_MATERIAL_CHANGE",
            "Invoice amount, vendor, tax, or bank details changed after submission; "
            "resubmit for approval.",
        )

    if wfv.require_maker_checker and actor_user_id == ins.submitted_by_user_id:
        raise AppError(
            403,
            "MAKER_CHECKER_VIOLATION",
            "Maker-checker policy prohibits approving a request you submitted.",
        )

    applicable_steps = sorted(
        session.exec(
            select(ApprovalStep).where(
                ApprovalStep.org_id == org_id,
                ApprovalStep.workflow_version_id == wfv.id,
                ApprovalStep.min_amount_paise <= inv.total_paise,
            )
        ).all(),
        key=lambda s: s.step_order,
    )
    current_step = next(
        (s for s in applicable_steps if s.step_order == ins.current_step_order), None
    )
    if current_step is None:
        raise AppError(409, "STEP_NOT_FOUND", "Current approval step missing.")

    # Prevent same user identity from approving multiple sequential steps in one instance
    prior_by_actor = session.exec(
        select(ApprovalDecision).where(
            ApprovalDecision.org_id == org_id,
            ApprovalDecision.instance_id == ins.id,
            ApprovalDecision.actor_user_id == actor_user_id,
            ApprovalDecision.decision == "approved",
        )
    ).first()
    if prior_by_actor is not None and decision == "approved":
        raise AppError(
            403,
            "DUPLICATE_IDENTITY_APPROVAL",
            "Same user identity cannot approve multiple sequential steps.",
        )

    required_role = (
        current_step.escalate_to_role if ins.status == "escalated" else current_step.required_role
    )
    delegated_from: str | None = None
    if actor_role != required_role and actor_role != "FINANCE_ADMIN":
        today = date.today()
        deleg = session.exec(
            select(Delegation).where(
                Delegation.org_id == org_id,
                Delegation.delegate_user_id == actor_user_id,
                Delegation.role_scope == required_role,
                Delegation.active == True,  # noqa: E712
                Delegation.valid_from <= today,
                Delegation.valid_to >= today,
            )
        ).first()
        if deleg is None:
            raise AppError(
                403,
                "ROLE_OR_DELEGATION_REQUIRED",
                f"Step {current_step.step_order} requires {required_role} or active delegation.",
            )
        delegated_from = deleg.delegator_user_id

    session.add(
        ApprovalDecision(
            id=f"ADEC-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            instance_id=ins.id,
            step_order=current_step.step_order,
            actor_user_id=actor_user_id,
            delegated_from_user_id=delegated_from,
            decision=decision,
            comment=comment.strip(),
        )
    )

    if decision == "rejected":
        ins.status = "rejected"
        ins.completed_at = _utc_now()
        inv.approval_status = "rejected"
    else:
        next_steps = [s for s in applicable_steps if s.step_order > current_step.step_order]
        if next_steps:
            nxt = next_steps[0]
            ins.current_step_order = nxt.step_order
            ins.status = "pending"
            ins.deadline_at = _utc_now() + timedelta(hours=nxt.sla_hours)
        else:
            ins.status = "approved"
            ins.completed_at = _utc_now()
            inv.approval_status = "approved"
            inv.approved_amount_paise = inv.total_paise

    session.add(ins)
    session.add(inv)
    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type=f"approval.{decision}",
        entity_type="approval_instance",
        entity_id=ins.id,
        payload={"step_order": current_step.step_order, "status": ins.status},
    )
    return ins
