import logging
import socket
import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_
from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.database import engine
from app.core.tenant import set_tenant_context
from app.integrations.clamav import ClamAVScanner
from app.integrations.storage import S3StorageAdapter
from app.models.entities import AuditEvent, Document, DocumentJob, WorkerHeartbeat
from app.services.extractor import extract_document_fields

logger = logging.getLogger("ledgerloop.document_worker")

LEASE_SECONDS = 60


def claim_next_job(session: Session, worker_id: str) -> DocumentJob | None:
    """Claim one pending or lease-expired job using SKIP LOCKED on PostgreSQL."""
    now = datetime.now(UTC)
    stmt = (
        select(DocumentJob)
        .where(
            or_(
                DocumentJob.status == "pending",
                (DocumentJob.status == "processing") & (DocumentJob.lease_expires_at < now),
            )
        )
        .order_by(DocumentJob.created_at)
        .limit(1)
    )
    if session.bind and session.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    job = session.exec(stmt).first()
    if job is None:
        return None
    job_org_id = job.org_id
    job.status = "processing"
    job.attempts += 1
    job.lease_owner = worker_id
    job.lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)
    job.updated_at = now
    session.add(job)
    session.commit()
    set_tenant_context(session, job_org_id)
    session.refresh(job)
    return job


def process_document_job(
    session: Session,
    storage: S3StorageAdapter,
    scanner: ClamAVScanner,
    job: DocumentJob,
) -> Document:
    """Execute Quarantine/Scan -> Extraction -> Validation for one DocumentJob."""
    set_tenant_context(session, job.org_id)
    now = datetime.now(UTC)
    doc = session.exec(
        select(Document).where(Document.id == job.document_id, Document.org_id == job.org_id)
    ).first()
    if doc is None:
        job.status = "failed"
        job.last_error = "Document record not found"
        job.updated_at = now
        session.add(job)
        session.commit()
        raise ValueError(f"Document {job.document_id} missing for job {job.id}")

    doc_org_id = doc.org_id
    doc.pipeline_status = "processing"
    doc.updated_at = now
    session.add(doc)
    session.commit()
    set_tenant_context(session, doc_org_id)

    try:
        raw_bytes = storage.get_bytes(key=doc.storage_key)
        scan = scanner.scan_bytes(raw_bytes)
        doc.scan_status = scan.status

        if scan.status == "quarantined":
            doc.pipeline_status = "quarantined"
            doc.validation_findings_json = [
                {"field": "security", "severity": "high", "message": f"Quarantined: {scan.detail}"}
            ]
            doc.updated_at = datetime.now(UTC)
            job.status = "quarantined"
            job.lease_owner = None
            job.lease_expires_at = None
            job.last_error = scan.detail
            job.updated_at = datetime.now(UTC)
            session.add(
                AuditEvent(
                    id=f"AUD-QUAR-{uuid.uuid4().hex[:8]}",
                    org_id=doc.org_id,
                    entity_type="document",
                    entity_id=doc.id,
                    event_type="document_quarantined",
                    actor="document_worker",
                    payload_json={"document_id": doc.id, "detail": scan.detail},
                )
            )
            session.add(doc)
            session.add(job)
            session.commit()
            set_tenant_context(session, doc_org_id)
            session.refresh(doc)
            return doc

        if scan.status == "failed":
            raise RuntimeError(f"Malware scan failed: {scan.detail}")

        output = extract_document_fields(raw_bytes, doc.content_type, doc.filename)
        doc.extraction_method = output.method
        doc.extraction_confidence = output.confidence
        doc.extracted_json = output.extracted
        doc.validation_findings_json = output.findings
        doc.pipeline_status = "awaiting_verification"
        doc.updated_at = datetime.now(UTC)

        job.status = "completed"
        job.lease_owner = None
        job.lease_expires_at = None
        job.last_error = None
        job.updated_at = datetime.now(UTC)
        session.add(
            AuditEvent(
                id=f"AUD-EXT-{uuid.uuid4().hex[:8]}",
                org_id=doc.org_id,
                entity_type="document",
                entity_id=doc.id,
                event_type="document_extracted",
                actor="document_worker",
                payload_json={
                    "document_id": doc.id,
                    "method": output.method,
                    "confidence": output.confidence,
                    "findings_count": len(output.findings),
                },
            )
        )
        session.add(doc)
        session.add(job)
        session.commit()
        set_tenant_context(session, doc_org_id)
        session.refresh(doc)
        return doc
    except Exception as exc:
        logger.warning("Job %s failed (attempt %s): %s", job.id, job.attempts, exc)
        err_msg = str(exc)[:400]
        job.last_error = err_msg
        job.lease_owner = None
        job.lease_expires_at = None
        job.updated_at = datetime.now(UTC)
        if job.attempts < job.max_attempts:
            job.status = "pending"
            doc.pipeline_status = "pending"
        else:
            job.status = "failed"
            doc.pipeline_status = "failed"
            doc.validation_findings_json = [
                {"field": "pipeline", "severity": "high", "message": err_msg}
            ]
        doc.updated_at = datetime.now(UTC)
        session.add(doc)
        session.add(job)
        session.commit()
        set_tenant_context(session, doc_org_id)
        session.refresh(doc)
        return doc


def run_worker_loop(poll_interval: float = 2.0) -> None:
    settings = get_settings()
    storage = S3StorageAdapter(settings)
    scanner = ClamAVScanner(settings)
    worker_id = f"{socket.gethostname()}-{uuid.uuid4().hex[:6]}"
    logger.info("Starting LedgerLoop durable document worker (%s)", worker_id)

    while True:
        try:
            with Session(engine) as session:
                # Worker polls with empty tenant context only on document_jobs?
                # Wait: document_jobs has FORCE RLS! On PostgreSQL, the worker must either
                # use migration/worker connection OR iterate organizations.
                # Let's query organizations (global table, no RLS) and claim per-org!
                from app.models.entities import Organization

                org_ids = [o.id for o in session.exec(select(Organization)).all()]
                processed_any = False
                processed_count = 0
                for org_id in org_ids:
                    set_tenant_context(session, org_id)
                    job = claim_next_job(session, worker_id)
                    if job is not None:
                        process_document_job(session, storage, scanner, job)
                        processed_any = True
                        processed_count += 1
                hb = session.get(WorkerHeartbeat, worker_id)
                if hb is None:
                    hb = WorkerHeartbeat(
                        worker_name=worker_id,
                        status="healthy",
                        last_seen_at=datetime.now(UTC),
                        processed_jobs=processed_count,
                        details_json={"orgs_polled": len(org_ids)},
                    )
                else:
                    hb.last_seen_at = datetime.now(UTC)
                    hb.processed_jobs += processed_count
                    hb.details_json = {"orgs_polled": len(org_ids)}
                session.add(hb)
                session.commit()
                if not processed_any:
                    time.sleep(poll_interval)
        except Exception as exc:
            logger.exception("Document worker loop error: %s", exc)
            time.sleep(poll_interval)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_worker_loop()
