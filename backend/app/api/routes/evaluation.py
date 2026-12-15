from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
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
from app.integrations.groq_client import GroqAdapter
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import EvaluationResult, EvaluationRun
from app.services.benchmark import run_fair_evaluation

router = APIRouter(prefix="/evaluation", tags=["evaluation"])


def get_hindsight_adapter(settings: Annotated[Settings, Depends(get_settings)]) -> HindsightAdapter:
    return HindsightAdapter(settings)


def get_groq_adapter(settings: Annotated[Settings, Depends(get_settings)]) -> GroqAdapter:
    return GroqAdapter(settings)


class CreateEvaluationRequest(BaseModel):
    seed: int = 42
    max_cases: int = Field(default=24, ge=6, le=32)


@router.post("/runs", dependencies=[Depends(require_csrf)])
def create_evaluation_run(
    body: CreateEvaluationRequest,
    auth: Annotated[AuthContext, Depends(require_roles("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN"))],
    session: Annotated[Session, Depends(get_tenant_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    hindsight: Annotated[HindsightAdapter, Depends(get_hindsight_adapter)],
    groq: Annotated[GroqAdapter, Depends(get_groq_adapter)],
):
    run = run_fair_evaluation(
        session=session,
        settings=settings,
        hindsight=hindsight,
        groq=groq,
        org_id=auth.org_id,
        seed=body.seed,
        max_cases=body.max_cases,
    )
    return run.model_dump()


@router.get("/runs")
def list_evaluation_runs(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    runs = session.exec(
        select(EvaluationRun)
        .where(EvaluationRun.org_id == auth.org_id)
        .order_by(EvaluationRun.created_at.desc())
    ).all()
    return {"items": [r.model_dump() for r in runs]}


@router.get("/runs/{run_id}")
def get_evaluation_run(
    run_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    run = session.exec(
        select(EvaluationRun).where(
            EvaluationRun.id == run_id, EvaluationRun.org_id == auth.org_id
        )
    ).first()
    if run is None:
        raise AppError(404, "RUN_NOT_FOUND", f"Evaluation run {run_id} not found.")
    results = session.exec(
        select(EvaluationResult)
        .where(EvaluationResult.run_id == run_id, EvaluationResult.org_id == auth.org_id)
        .order_by(EvaluationResult.round_num, EvaluationResult.case_id)
    ).all()
    return {
        "run": run.model_dump(),
        "results": [r.model_dump() for r in results],
    }
