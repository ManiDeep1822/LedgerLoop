from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.core.auth import (
    AuthContext,
    get_tenant_session,
    require_csrf,
    require_roles,
)
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import ALL_ROLES, api_rate_limiter
from app.core.tenant import set_tenant_context
from app.models.entities import AnomalyFinding, AssistantQuery, MemoryEvent
from app.services.intelligence import (
    answer_financial_question,
    evaluate_policy_precedence,
    record_memory_event,
    scan_anomalies,
    supersede_memory_event,
)

router = APIRouter(tags=["intelligence"])
LEAD_ROLES = ("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN")
ADMIN_ROLES = ("CONTROLLER", "FINANCE_ADMIN")


class MemoryEventIn(BaseModel):
    module: str
    event_type: str
    source_entity_type: str
    source_entity_id: str
    observed_problem: str = Field(min_length=3)
    verified_decision: str = Field(min_length=2)
    reasoning: str = ""
    policy_version: str = "v1"
    tax_rule_version: str | None = None


class SupersedeIn(BaseModel):
    reason: str = Field(min_length=3)
    replacement_decision: str | None = None


class AssistantAskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    from_date: date | None = None
    to_date: date | None = None


class ReviewAnomalyIn(BaseModel):
    status: str = "reviewed"  # reviewed | dismissed


@router.get("/memory/events")
def list_memory_events_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    module: str | None = None,
) -> dict[str, Any]:
    q = select(MemoryEvent).where(MemoryEvent.org_id == auth.org_id)
    if module:
        q = q.where(MemoryEvent.module == module)
    rows = list(session.exec(q.order_by(MemoryEvent.created_at.desc())).all())
    return {
        "items": [
            {
                "id": e.id,
                "module": e.module,
                "event_type": e.event_type,
                "source_entity_type": e.source_entity_type,
                "source_entity_id": e.source_entity_id,
                "observed_problem": e.observed_problem,
                "verified_decision": e.verified_decision,
                "reasoning": e.reasoning,
                "policy_version": e.policy_version,
                "tax_rule_version": e.tax_rule_version,
                "hindsight_document_id": e.hindsight_document_id,
                "hindsight_operation_id": e.hindsight_operation_id,
                "retention_status": e.retention_status,
                "supersession_status": e.supersession_status,
                "superseded_by_id": e.superseded_by_id,
                "created_at": e.created_at.isoformat(),
            }
            for e in rows
        ]
    }


@router.post("/memory/events", status_code=201)
def create_memory_event_route(
    body: MemoryEventIn,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    ev = record_memory_event(
        session, org_id=auth.org_id, actor_user_id=auth.user_id, **body.model_dump()
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(ev)
    return {
        "id": ev.id,
        "retention_status": ev.retention_status,
        "hindsight_document_id": ev.hindsight_document_id,
        "hindsight_operation_id": ev.hindsight_operation_id,
    }


@router.post("/memory/events/{event_id}/supersede")
def supersede_memory_event_route(
    event_id: str,
    body: SupersedeIn,
    auth: Annotated[AuthContext, Depends(require_roles(*ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    ev = supersede_memory_event(
        session,
        org_id=auth.org_id,
        event_id=event_id,
        actor_user_id=auth.user_id,
        reason=body.reason,
        replacement_decision=body.replacement_decision,
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(ev)
    return {
        "id": ev.id,
        "supersession_status": ev.supersession_status,
        "superseded_by_id": ev.superseded_by_id,
    }


@router.get("/intelligence/precedence")
def policy_precedence_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    policy_version: str = "v1",
    tax_rule_version: str | None = None,
) -> dict[str, Any]:
    return evaluate_policy_precedence(
        session,
        org_id=auth.org_id,
        current_policy_version=policy_version,
        current_tax_rule_version=tax_rule_version,
    )


@router.get("/intelligence/summary")
def intelligence_summary_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    events = list(
        session.exec(select(MemoryEvent).where(MemoryEvent.org_id == auth.org_id)).all()
    )
    anoms = list(
        session.exec(select(AnomalyFinding).where(AnomalyFinding.org_id == auth.org_id)).all()
    )
    queries = list(
        session.exec(select(AssistantQuery).where(AssistantQuery.org_id == auth.org_id)).all()
    )
    return {
        "memory_events_total": len(events),
        "memory_events_active": sum(1 for e in events if e.supersession_status == "active"),
        "memory_events_synchronized": sum(
            1 for e in events if e.retention_status == "synchronized"
        ),
        "open_anomalies_count": sum(1 for a in anoms if a.status == "open"),
        "assistant_queries_count": len(queries),
    }


@router.post("/intelligence/assistant/ask")
def ask_assistant_route(
    body: AssistantAskIn,
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    if not api_rate_limiter.check_and_record(
        f"assistant:{auth.org_id}:{auth.user_id}",
        session=session,
        enabled=get_settings().rate_limit_enabled,
    ):
        raise AppError(429, "RATE_LIMITED", "Too many assistant requests. Please slow down.")
    aq = answer_financial_question(
        session,
        org_id=auth.org_id,
        actor_user_id=auth.user_id,
        question=body.question,
        from_date=body.from_date,
        to_date=body.to_date,
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(aq)
    return {
        "id": aq.id,
        "question": aq.question,
        "answer_markdown": aq.answer_markdown,
        "citations": aq.citations_json,
        "hindsight_memory_ids": aq.hindsight_memory_ids,
        "model_used": aq.model_used,
        "created_at": aq.created_at.isoformat(),
    }


@router.get("/intelligence/assistant/history")
def assistant_history_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    rows = list(
        session.exec(
            select(AssistantQuery)
            .where(AssistantQuery.org_id == auth.org_id)
            .order_by(AssistantQuery.created_at.desc())
        ).all()
    )
    return {
        "items": [
            {
                "id": q.id,
                "question": q.question,
                "answer_markdown": q.answer_markdown,
                "citations": q.citations_json,
                "hindsight_memory_ids": q.hindsight_memory_ids,
                "model_used": q.model_used,
                "created_at": q.created_at.isoformat(),
            }
            for q in rows[:20]
        ]
    }


@router.get("/intelligence/anomalies")
def list_anomalies_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    rows = list(
        session.exec(
            select(AnomalyFinding)
            .where(AnomalyFinding.org_id == auth.org_id)
            .order_by(AnomalyFinding.created_at.desc())
        ).all()
    )
    return {
        "items": [
            {
                "id": a.id,
                "finding_type": a.finding_type,
                "severity": a.severity,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "detection_method": a.detection_method,
                "explanation": a.explanation,
                "evidence": a.evidence_json,
                "status": a.status,
                "created_at": a.created_at.isoformat(),
            }
            for a in rows
        ]
    }


@router.post("/intelligence/anomalies/scan")
def scan_anomalies_route(
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    created = scan_anomalies(session, org_id=auth.org_id)
    session.commit()
    return {"new_findings_count": len(created)}


@router.post("/intelligence/anomalies/{anomaly_id}/review")
def review_anomaly_route(
    anomaly_id: str,
    body: ReviewAnomalyIn,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    if body.status not in {"reviewed", "dismissed"}:
        raise AppError(422, "INVALID_STATUS", "Status must be reviewed or dismissed.")
    a = session.exec(
        select(AnomalyFinding).where(
            AnomalyFinding.org_id == auth.org_id, AnomalyFinding.id == anomaly_id
        )
    ).first()
    if a is None:
        raise AppError(404, "ANOMALY_NOT_FOUND", "Anomaly finding not found.")
    a.status = body.status
    a.reviewed_by_user_id = auth.user_id
    a.reviewed_at = datetime.now(UTC)
    aid, status = a.id, a.status
    session.add(a)
    session.commit()
    return {"id": aid, "status": status}
