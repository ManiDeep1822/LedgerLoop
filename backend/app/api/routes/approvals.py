from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends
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
    ApprovalDecision,
    ApprovalInstance,
    ApprovalStep,
    ApprovalWorkflow,
    ApprovalWorkflowVersion,
    Delegation,
    Invoice,
    Vendor,
)
from app.services.approvals import (
    create_delegation,
    create_workflow_with_version,
    decide_approval_step,
    submit_invoice_for_approval,
)

router = APIRouter(tags=["approvals"])
ADMIN_ROLES = ("CONTROLLER", "FINANCE_ADMIN")
APPROVAL_ROLES = ("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN")


class WorkflowStepIn(BaseModel):
    step_order: int = 1
    required_role: str
    min_amount_paise: int = Field(default=0, ge=0)
    sla_hours: int = Field(default=48, ge=1)
    escalate_to_role: str = "FINANCE_ADMIN"


class WorkflowCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    min_amount_paise: int = Field(default=0, ge=0)
    max_amount_paise: int | None = None
    department: str = "any"
    cost_center: str = "any"
    require_maker_checker: bool = True
    steps: list[WorkflowStepIn] = Field(min_length=1)
    activate_immediately: bool = True


class DelegationCreateIn(BaseModel):
    delegate_user_id: str
    role_scope: str = "AP_LEAD"
    valid_from: date
    valid_to: date


class DecisionIn(BaseModel):
    decision: str
    comment: str = ""


@router.get("/approvals")
def list_approvals(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    status: str | None = None,
) -> dict[str, Any]:
    stmt = (
        select(ApprovalInstance, Invoice, Vendor)
        .join(
            Invoice,
            (Invoice.id == ApprovalInstance.invoice_id)
            & (Invoice.org_id == ApprovalInstance.org_id),
        )
        .join(Vendor, (Vendor.id == Invoice.vendor_id) & (Vendor.org_id == Invoice.org_id))
        .where(ApprovalInstance.org_id == auth.org_id)
        .order_by(ApprovalInstance.created_at.desc())
    )
    if status:
        stmt = stmt.where(ApprovalInstance.status == status)
    rows = session.exec(stmt).all()
    return {
        "items": [
            {
                "id": ins.id,
                "invoice_id": inv.id,
                "invoice_number": inv.invoice_number,
                "vendor_name": v.name,
                "total_paise": inv.total_paise,
                "workflow_version_id": ins.workflow_version_id,
                "current_step_order": ins.current_step_order,
                "status": ins.status,
                "deadline_at": ins.deadline_at.isoformat() if ins.deadline_at else None,
                "created_at": ins.created_at.isoformat(),
            }
            for ins, inv, v in rows
        ]
    }


@router.get("/approvals/{instance_id}")
def get_approval_detail(
    instance_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    ins = session.exec(
        select(ApprovalInstance).where(
            ApprovalInstance.org_id == auth.org_id, ApprovalInstance.id == instance_id
        )
    ).first()
    if ins is None:
        raise AppError(404, "APPROVAL_INSTANCE_NOT_FOUND", "Approval instance not found.")
    inv = session.exec(
        select(Invoice).where(Invoice.org_id == auth.org_id, Invoice.id == ins.invoice_id)
    ).one()
    steps = list(
        session.exec(
            select(ApprovalStep)
            .where(
                ApprovalStep.org_id == auth.org_id,
                ApprovalStep.workflow_version_id == ins.workflow_version_id,
            )
            .order_by(ApprovalStep.step_order)
        ).all()
    )
    decisions = list(
        session.exec(
            select(ApprovalDecision)
            .where(
                ApprovalDecision.org_id == auth.org_id,
                ApprovalDecision.instance_id == ins.id,
            )
            .order_by(ApprovalDecision.created_at)
        ).all()
    )
    return {
        "instance": {
            "id": ins.id,
            "invoice_id": ins.invoice_id,
            "workflow_version_id": ins.workflow_version_id,
            "current_step_order": ins.current_step_order,
            "status": ins.status,
            "submitted_by_user_id": ins.submitted_by_user_id,
            "deadline_at": ins.deadline_at.isoformat() if ins.deadline_at else None,
        },
        "invoice": {
            "id": inv.id,
            "invoice_number": inv.invoice_number,
            "total_paise": inv.total_paise,
            "approval_status": inv.approval_status,
            "posting_status": inv.posting_status,
        },
        "steps": [
            {
                "step_order": s.step_order,
                "required_role": s.required_role,
                "min_amount_paise": s.min_amount_paise,
                "sla_hours": s.sla_hours,
            }
            for s in steps
        ],
        "decisions": [
            {
                "id": d.id,
                "step_order": d.step_order,
                "actor_user_id": d.actor_user_id,
                "delegated_from_user_id": d.delegated_from_user_id,
                "decision": d.decision,
                "comment": d.comment,
                "created_at": d.created_at.isoformat(),
            }
            for d in decisions
        ],
    }


@router.post("/approvals/invoices/{invoice_id}/submit")
def submit_for_approval_route(
    invoice_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    ins = submit_invoice_for_approval(
        session,
        org_id=auth.org_id,
        invoice_id=invoice_id,
        actor_user_id=auth.user_id,
    )
    iid = ins.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(ApprovalInstance).where(
            ApprovalInstance.org_id == auth.org_id, ApprovalInstance.id == iid
        )
    ).one()
    return {
        "id": fresh.id,
        "status": fresh.status,
        "workflow_version_id": fresh.workflow_version_id,
    }


@router.post("/approvals/{instance_id}/decide")
def decide_approval_route(
    instance_id: str,
    body: DecisionIn,
    auth: Annotated[AuthContext, Depends(require_roles(*APPROVAL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    ins = decide_approval_step(
        session,
        org_id=auth.org_id,
        instance_id=instance_id,
        actor_user_id=auth.user_id,
        actor_role=auth.role,
        decision=body.decision,
        comment=body.comment,
    )
    iid = ins.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(ApprovalInstance).where(
            ApprovalInstance.org_id == auth.org_id, ApprovalInstance.id == iid
        )
    ).one()
    return {
        "id": fresh.id,
        "status": fresh.status,
        "current_step_order": fresh.current_step_order,
    }


@router.get("/approval-workflows")
def list_approval_workflows(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    wfs = session.exec(select(ApprovalWorkflow).where(ApprovalWorkflow.org_id == auth.org_id)).all()
    versions = session.exec(
        select(ApprovalWorkflowVersion)
        .where(ApprovalWorkflowVersion.org_id == auth.org_id)
        .order_by(ApprovalWorkflowVersion.version_number.desc())
    ).all()
    steps = session.exec(
        select(ApprovalStep)
        .where(ApprovalStep.org_id == auth.org_id)
        .order_by(ApprovalStep.step_order)
    ).all()
    return {
        "workflows": [
            {
                "id": w.id,
                "name": w.name,
                "description": w.description,
                "active_version_id": w.active_version_id,
            }
            for w in wfs
        ],
        "versions": [
            {
                "id": v.id,
                "workflow_id": v.workflow_id,
                "version_number": v.version_number,
                "status": v.status,
                "min_amount_paise": v.min_amount_paise,
                "max_amount_paise": v.max_amount_paise,
                "department": v.department,
                "cost_center": v.cost_center,
                "require_maker_checker": v.require_maker_checker,
                "steps": [
                    {
                        "step_order": s.step_order,
                        "required_role": s.required_role,
                        "min_amount_paise": s.min_amount_paise,
                    }
                    for s in steps
                    if s.workflow_version_id == v.id
                ],
            }
            for v in versions
        ],
    }


@router.post("/approval-workflows")
def create_approval_workflow_route(
    body: WorkflowCreateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    wf, wfv = create_workflow_with_version(
        session,
        org_id=auth.org_id,
        actor_user_id=auth.user_id,
        name=body.name,
        description=body.description,
        min_amount_paise=body.min_amount_paise,
        max_amount_paise=body.max_amount_paise,
        department=body.department,
        cost_center=body.cost_center,
        require_maker_checker=body.require_maker_checker,
        steps=[s.model_dump() for s in body.steps],
        activate_immediately=body.activate_immediately,
    )
    wfv_id = wfv.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(ApprovalWorkflowVersion).where(
            ApprovalWorkflowVersion.org_id == auth.org_id,
            ApprovalWorkflowVersion.id == wfv_id,
        )
    ).one()
    return {
        "workflow_id": fresh.workflow_id,
        "version_id": fresh.id,
        "version_number": fresh.version_number,
        "status": fresh.status,
    }


@router.get("/delegations")
def list_delegations(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    rows = session.exec(select(Delegation).where(Delegation.org_id == auth.org_id)).all()
    return {
        "items": [
            {
                "id": d.id,
                "delegator_user_id": d.delegator_user_id,
                "delegate_user_id": d.delegate_user_id,
                "role_scope": d.role_scope,
                "valid_from": d.valid_from.isoformat(),
                "valid_to": d.valid_to.isoformat(),
                "active": d.active,
            }
            for d in rows
        ]
    }


@router.post("/delegations")
def create_delegation_route(
    body: DelegationCreateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*APPROVAL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    d = create_delegation(
        session,
        org_id=auth.org_id,
        delegator_user_id=auth.user_id,
        delegate_user_id=body.delegate_user_id,
        role_scope=body.role_scope,
        valid_from=body.valid_from,
        valid_to=body.valid_to,
    )
    did = d.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(Delegation).where(Delegation.org_id == auth.org_id, Delegation.id == did)
    ).one()
    return {"id": fresh.id, "role_scope": fresh.role_scope}
