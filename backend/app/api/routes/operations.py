from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.auth import AuthContext, get_tenant_session, require_roles
from app.core.database import get_session
from app.core.security import ALL_ROLES
from app.models.entities import WorkerHeartbeat
from app.services.integrity import run_integrity_checks

router = APIRouter(tags=["operations"])


@router.get("/health/live")
def health_live() -> dict[str, str]:
    return {"status": "live"}


@router.get("/health/ready")
def health_ready(
    response: Response,
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, Any]:
    db_ok = False
    worker_status = "unknown"
    try:
        session.exec(text("SELECT 1")).one()
        db_ok = True
        hb = session.exec(
            select(WorkerHeartbeat).order_by(WorkerHeartbeat.last_seen_at.desc())
        ).first()
        if hb is not None:
            tz = UTC if hb.last_seen_at.tzinfo is None else hb.last_seen_at.tzinfo
            age_sec = (datetime.now(UTC) - hb.last_seen_at.replace(tzinfo=tz)).total_seconds()
            worker_status = "healthy" if age_sec < 60 else "stale"
        else:
            worker_status = "not_seen"
    except Exception:
        db_ok = False

    if not db_ok:
        response.status_code = 503
        return {"status": "not_ready", "database": "down", "worker": worker_status}

    return {"status": "ready", "database": "up", "worker": worker_status}


@router.get("/metrics")
def prometheus_metrics(session: Annotated[Session, Depends(get_session)]) -> Response:
    worker_healthy = 0
    processed_jobs = 0
    rate_bucket_count = 0
    try:
        hb = session.exec(
            select(WorkerHeartbeat).order_by(WorkerHeartbeat.last_seen_at.desc())
        ).first()
        if hb is not None:
            tz = UTC if hb.last_seen_at.tzinfo is None else hb.last_seen_at.tzinfo
            age_sec = (datetime.now(UTC) - hb.last_seen_at.replace(tzinfo=tz)).total_seconds()
            worker_healthy = 1 if age_sec < 60 else 0
            processed_jobs = int(hb.processed_jobs)
        rate_bucket_count = int(
            session.exec(text("SELECT COUNT(*) FROM rate_limit_buckets")).one()[0]
        )
    except Exception:
        pass

    lines = [
        "# HELP ledgerloop_up LedgerLoop API process availability",
        "# TYPE ledgerloop_up gauge",
        "ledgerloop_up 1",
        "# HELP ledgerloop_worker_healthy Whether worker heartbeat is fresh (<60s)",
        "# TYPE ledgerloop_worker_healthy gauge",
        f"ledgerloop_worker_healthy {worker_healthy}",
        "# HELP ledgerloop_worker_processed_jobs_total Total jobs processed by latest worker",
        "# TYPE ledgerloop_worker_processed_jobs_total counter",
        f"ledgerloop_worker_processed_jobs_total {processed_jobs}",
        "# HELP ledgerloop_rate_limit_buckets Active distributed rate limit buckets",
        "# TYPE ledgerloop_rate_limit_buckets gauge",
        f"ledgerloop_rate_limit_buckets {rate_bucket_count}",
    ]
    return Response(content="\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


@router.get("/operations/integrity-check")
def operations_integrity_check(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    return run_integrity_checks(session, org_id=auth.org_id)
