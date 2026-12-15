from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlmodel import Session

from app.core.config import Settings, get_settings
from app.core.database import get_session

router = APIRouter(tags=["system"])


class HealthResponse(BaseModel):
    status: str


class ServiceStatus(BaseModel):
    status: str
    detail: str


class SystemStatusResponse(BaseModel):
    environment: str
    timestamp: str
    database: ServiceStatus
    memory: ServiceStatus
    model: ServiceStatus


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/system/status", response_model=SystemStatusResponse)
def system_status(
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SystemStatusResponse:
    try:
        session.exec(text("SELECT 1"))
        db_status = ServiceStatus(status="online", detail="SQLite connected")
    except Exception:
        db_status = ServiceStatus(status="unavailable", detail="Database check failed")

    if settings.hindsight_base_url and settings.hindsight_api_key:
        memory_status = ServiceStatus(
            status="configured",
            detail=f"Bank: {settings.hindsight_demo_bank}",
        )
    else:
        memory_status = ServiceStatus(
            status="unconfigured",
            detail="Hindsight credentials not configured",
        )

    if settings.groq_api_key:
        model_status = ServiceStatus(
            status="configured",
            detail=f"Model: {settings.groq_model}",
        )
    else:
        model_status = ServiceStatus(
            status="unconfigured",
            detail="Groq API key not configured",
        )

    return SystemStatusResponse(
        environment=settings.app_env,
        timestamp=datetime.now(UTC).isoformat(),
        database=db_status,
        memory=memory_status,
        model=model_status,
    )
