from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.core.config import Settings, get_settings
from app.core.database import get_session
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


@router.post("/runs")
def create_evaluation_run(
    body: CreateEvaluationRequest,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    hindsight: Annotated[HindsightAdapter, Depends(get_hindsight_adapter)],
    groq: Annotated[GroqAdapter, Depends(get_groq_adapter)],
):
    run = run_fair_evaluation(
        session=session,
        settings=settings,
        hindsight=hindsight,
        groq=groq,
        seed=body.seed,
        max_cases=body.max_cases,
    )
    return run.model_dump()


@router.get("/runs")
def list_evaluation_runs(session: Annotated[Session, Depends(get_session)]):
    runs = session.exec(select(EvaluationRun).order_by(EvaluationRun.created_at.desc())).all()
    return {"items": [r.model_dump() for r in runs]}


@router.get("/runs/{run_id}")
def get_evaluation_run(
    run_id: str,
    session: Annotated[Session, Depends(get_session)],
):
    run = session.get(EvaluationRun, run_id)
    if run is None:
        raise AppError(404, "RUN_NOT_FOUND", f"Evaluation run {run_id} not found.")
    results = session.exec(
        select(EvaluationResult)
        .where(EvaluationResult.run_id == run_id)
        .order_by(EvaluationResult.round_num, EvaluationResult.case_id)
    ).all()
    return {
        "run": run.model_dump(),
        "results": [r.model_dump() for r in results],
    }
