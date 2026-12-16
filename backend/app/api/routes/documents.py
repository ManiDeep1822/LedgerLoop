import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.api.routes.invoices import InvoiceItemInput, run_invoice_match
from app.core.auth import (
    WRITE_ROLES,
    AuthContext,
    get_current_auth,
    get_tenant_session,
    require_csrf,
    require_roles,
)
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import api_rate_limiter
from app.core.tenant import set_tenant_context
from app.integrations.clamav import ClamAVScanner
from app.integrations.storage import (
    S3StorageAdapter,
    compute_sha256,
    detect_magic_content_type,
    sanitize_filename,
)
from app.models.entities import (
    AuditEvent,
    Document,
    DocumentJob,
    DocumentVersion,
    Invoice,
    InvoiceItem,
    PurchaseOrder,
    Vendor,
)
from app.services.matcher import normalize_invoice_number
from app.workers.document_worker import process_document_job

router = APIRouter(prefix="/documents", tags=["documents"])


def _serialize_doc(d: Document) -> dict:
    return {
        "id": d.id,
        "org_id": d.org_id,
        "entity_type": d.entity_type,
        "entity_id": d.entity_id,
        "filename": d.filename,
        "content_type": d.content_type,
        "size_bytes": d.size_bytes,
        "sha256_hash": d.sha256_hash,
        "current_version": d.current_version,
        "scan_status": d.scan_status,
        "pipeline_status": d.pipeline_status,
        "extraction_method": d.extraction_method,
        "extraction_confidence": d.extraction_confidence,
        "extracted_json": d.extracted_json,
        "validation_findings_json": d.validation_findings_json,
        "verified_by_user_id": d.verified_by_user_id,
        "verified_at": d.verified_at.isoformat() if d.verified_at else None,
        "created_at": d.created_at.isoformat(),
        "updated_at": d.updated_at.isoformat(),
    }


class VerifyDocumentRequest(BaseModel):
    vendor_id: str
    po_id: str | None = None
    invoice_number: str = Field(min_length=1, max_length=60)
    invoice_date: datetime
    due_date: datetime
    currency: str = Field(default="INR", max_length=8)
    discount_paise: int = Field(default=0, ge=0)
    note_type: str = Field(default="standard", pattern="^(standard|credit_note|debit_note)$")
    revision_of_invoice_id: str | None = None
    items: list[InvoiceItemInput] = Field(min_length=1)


@router.get("")
def list_documents(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    pipeline_status: str = Query(default=""),
    entity_type: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    docs = session.exec(
        select(Document)
        .where(Document.org_id == auth.org_id, Document.archived_at.is_(None))
        .order_by(Document.created_at.desc())
    ).all()
    if pipeline_status:
        docs = [d for d in docs if d.pipeline_status == pipeline_status]
    if entity_type:
        docs = [d for d in docs if d.entity_type == entity_type]
    total = len(docs)
    start = (page - 1) * page_size
    return {
        "items": [_serialize_doc(d) for d in docs[start : start + page_size]],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/upload", status_code=201, dependencies=[Depends(require_csrf)])
async def upload_document(
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    file: Annotated[UploadFile, File(...)],
    entity_type: Annotated[str, Form()] = "inbox",
    entity_id: Annotated[str | None, Form()] = None,
    document_id: Annotated[str | None, Form()] = None,
    process_now: Annotated[bool, Form()] = True,
):
    if entity_type not in {"inbox", "vendor", "purchase_order", "goods_receipt", "invoice"}:
        raise AppError(400, "INVALID_ENTITY_TYPE", "Unsupported entity_type.")
    if not api_rate_limiter.check_and_record(
        f"doc_upload:{auth.org_id}:{auth.user_id}",
        session=session,
        enabled=settings.rate_limit_enabled,
    ):
        raise AppError(429, "RATE_LIMITED", "Too many document uploads. Please wait and retry.")

    data = await file.read()
    if not data:
        raise AppError(400, "EMPTY_FILE", "Uploaded file is empty.")
    if len(data) > settings.max_upload_bytes:
        raise AppError(
            413,
            "FILE_TOO_LARGE",
            f"File exceeds maximum allowed size of {settings.max_upload_bytes} bytes.",
        )

    safe_name = sanitize_filename(file.filename or "document.pdf")
    try:
        detected_ct = detect_magic_content_type(data, safe_name)
    except ValueError as exc:
        raise AppError(400, "INVALID_FILE_TYPE", str(exc)) from exc

    sha256_hash = compute_sha256(data)
    storage = S3StorageAdapter(settings)
    now = datetime.now(UTC)

    # Check duplicate document hash within same tenant when creating a fresh document
    duplicate_of: str | None = None
    if not document_id:
        existing_dup = session.exec(
            select(Document).where(
                Document.org_id == auth.org_id,
                Document.sha256_hash == sha256_hash,
                Document.archived_at.is_(None),
            )
        ).first()
        if existing_dup:
            duplicate_of = existing_dup.id

    if document_id:
        doc = session.exec(
            select(Document).where(Document.id == document_id, Document.org_id == auth.org_id)
        ).first()
        if doc is None:
            raise AppError(404, "DOCUMENT_NOT_FOUND", "Document not found.")
        version_num = doc.current_version + 1
        stored = storage.put_bytes(
            org_id=auth.org_id,
            doc_id=doc.id,
            version=version_num,
            data=data,
            content_type=detected_ct,
        )
        doc.current_version = version_num
        doc.filename = safe_name
        doc.content_type = detected_ct
        doc.size_bytes = stored.size_bytes
        doc.sha256_hash = stored.sha256
        doc.storage_key = stored.key
        doc.scan_status = "pending"
        doc.pipeline_status = "pending"
        doc.updated_at = now
    else:
        doc_id = f"DOC-{uuid.uuid4().hex[:8].upper()}"
        version_num = 1
        stored = storage.put_bytes(
            org_id=auth.org_id,
            doc_id=doc_id,
            version=version_num,
            data=data,
            content_type=detected_ct,
        )
        doc = Document(
            id=doc_id,
            org_id=auth.org_id,
            entity_type=entity_type,
            entity_id=entity_id,
            filename=safe_name,
            content_type=detected_ct,
            size_bytes=stored.size_bytes,
            sha256_hash=stored.sha256,
            storage_bucket=stored.bucket,
            storage_key=stored.key,
            current_version=1,
            scan_status="pending",
            pipeline_status="pending",
            uploaded_by_user_id=auth.user_id,
            created_at=now,
            updated_at=now,
        )

    ver = DocumentVersion(
        id=f"DOCV-{uuid.uuid4().hex[:8].upper()}",
        org_id=auth.org_id,
        document_id=doc.id,
        version_number=version_num,
        sha256_hash=stored.sha256,
        storage_key=stored.key,
        size_bytes=stored.size_bytes,
        uploaded_by_user_id=auth.user_id,
        created_at=now,
    )
    job = DocumentJob(
        id=f"DJOB-{uuid.uuid4().hex[:8].upper()}",
        org_id=auth.org_id,
        document_id=doc.id,
        status="pending",
        attempts=0,
        max_attempts=3,
        idempotency_key=f"{doc.id}:v{version_num}:{uuid.uuid4().hex[:6]}",
        created_at=now,
        updated_at=now,
    )
    session.add(doc)
    session.flush()
    session.add(ver)
    session.add(job)
    session.add(
        AuditEvent(
            id=f"AUD-DOC-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="document",
            entity_id=doc.id,
            event_type="document_uploaded",
            actor=auth.full_name,
            payload_json={
                "document_id": doc.id,
                "version": version_num,
                "sha256": stored.sha256,
                "duplicate_of": duplicate_of,
            },
        )
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(doc)
    session.refresh(job)

    if process_now:
        scanner = ClamAVScanner(settings)
        job.attempts = 1
        session.add(job)
        session.commit()
        set_tenant_context(session, auth.org_id)
        doc = process_document_job(session, storage, scanner, job)

    return {"document": _serialize_doc(doc), "duplicate_of": duplicate_of}


@router.get("/{doc_id}")
def get_document_detail(
    doc_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    doc = session.exec(
        select(Document).where(Document.id == doc_id, Document.org_id == auth.org_id)
    ).first()
    if doc is None:
        raise AppError(404, "DOCUMENT_NOT_FOUND", "Document not found.")

    versions = session.exec(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == doc.id, DocumentVersion.org_id == auth.org_id)
        .order_by(DocumentVersion.version_number.desc())
    ).all()
    jobs = session.exec(
        select(DocumentJob)
        .where(DocumentJob.document_id == doc.id, DocumentJob.org_id == auth.org_id)
        .order_by(DocumentJob.created_at.desc())
    ).all()
    audits = session.exec(
        select(AuditEvent)
        .where(AuditEvent.entity_id == doc.id, AuditEvent.org_id == auth.org_id)
        .order_by(AuditEvent.created_at.desc())
    ).all()
    return {
        "document": _serialize_doc(doc),
        "versions": [
            {
                "id": v.id,
                "version_number": v.version_number,
                "sha256_hash": v.sha256_hash,
                "size_bytes": v.size_bytes,
                "created_at": v.created_at.isoformat(),
            }
            for v in versions
        ],
        "jobs": [
            {
                "id": j.id,
                "status": j.status,
                "attempts": j.attempts,
                "last_error": j.last_error,
                "created_at": j.created_at.isoformat(),
            }
            for j in jobs
        ],
        "audit_events": [
            {
                "id": a.id,
                "event_type": a.event_type,
                "actor": a.actor,
                "payload": a.payload_json,
                "created_at": a.created_at.isoformat(),
            }
            for a in audits
        ],
    }


@router.get("/{doc_id}/content")
def download_document_content(
    doc_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    doc = session.exec(
        select(Document).where(Document.id == doc_id, Document.org_id == auth.org_id)
    ).first()
    if doc is None:
        raise AppError(404, "DOCUMENT_NOT_FOUND", "Document not found.")
    if doc.scan_status == "quarantined":
        raise AppError(403, "DOCUMENT_QUARANTINED", "Quarantined documents cannot be downloaded.")

    storage = S3StorageAdapter(settings)
    content = storage.get_bytes(key=doc.storage_key)
    return Response(
        content=content,
        media_type=doc.content_type,
        headers={
            "Content-Disposition": f'inline; filename="{doc.filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{doc_id}/verify", dependencies=[Depends(require_csrf)])
def verify_and_create_invoice(
    doc_id: str,
    body: VerifyDocumentRequest,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
):
    doc = session.exec(
        select(Document).where(Document.id == doc_id, Document.org_id == auth.org_id)
    ).first()
    if doc is None:
        raise AppError(404, "DOCUMENT_NOT_FOUND", "Document not found.")
    if doc.scan_status == "quarantined" or doc.pipeline_status == "quarantined":
        raise AppError(409, "DOCUMENT_QUARANTINED", "Quarantined documents cannot create invoices.")
    if doc.pipeline_status == "completed" and doc.entity_type == "invoice" and doc.entity_id:
        raise AppError(409, "ALREADY_VERIFIED", f"Document already verified as {doc.entity_id}.")

    vendor = session.exec(
        select(Vendor).where(Vendor.id == body.vendor_id, Vendor.org_id == auth.org_id)
    ).first()
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", f"Vendor {body.vendor_id} not found.")
    if body.po_id:
        po = session.exec(
            select(PurchaseOrder).where(
                PurchaseOrder.id == body.po_id, PurchaseOrder.org_id == auth.org_id
            )
        ).first()
        if po is None:
            raise AppError(404, "PO_NOT_FOUND", f"Purchase order {body.po_id} not found.")

    source_map = {
        "application/pdf": "scanned_pdf" if doc.extraction_method == "tesseract_ocr" else "pdf",
        "image/png": "image",
        "image/jpeg": "image",
        "text/csv": "csv",
    }
    now = datetime.now(UTC)
    inv_id = f"INV-{uuid.uuid4().hex[:8].upper()}"
    line_sub = sum(it.qty * it.unit_price_paise + it.extra_charge_paise for it in body.items)
    subtotal_paise = max(0, line_sub - body.discount_paise)
    tax_paise = sum(it.tax_paise for it in body.items)
    total_paise = subtotal_paise + tax_paise

    inv = Invoice(
        id=inv_id,
        org_id=auth.org_id,
        vendor_id=vendor.id,
        po_id=body.po_id,
        invoice_number=body.invoice_number.strip(),
        normalized_invoice_number=normalize_invoice_number(body.invoice_number),
        invoice_date=body.invoice_date,
        due_date=body.due_date,
        currency=body.currency.strip().upper(),
        discount_paise=body.discount_paise,
        subtotal_paise=subtotal_paise,
        tax_paise=tax_paise,
        total_paise=total_paise,
        source_type=source_map.get(doc.content_type, "pdf"),
        document_id=doc.id,
        extraction_status="verified",
        verification_status="verified",
        revision_of_invoice_id=body.revision_of_invoice_id,
        note_type=body.note_type,
        created_at=now,
    )
    session.add(inv)
    session.flush()
    for it in body.items:
        session.add(
            InvoiceItem(
                id=f"INVI-{uuid.uuid4().hex[:8].upper()}",
                org_id=auth.org_id,
                invoice_id=inv_id,
                line_ref=it.line_ref.strip(),
                description=it.description.strip(),
                qty=it.qty,
                unit_price_paise=it.unit_price_paise,
                extra_charge_paise=it.extra_charge_paise,
                tax_paise=it.tax_paise,
            )
        )
    session.flush()

    doc.entity_type = "invoice"
    doc.entity_id = inv_id
    doc.pipeline_status = "completed"
    doc.verified_by_user_id = auth.user_id
    doc.verified_at = now
    doc.updated_at = now
    session.add(doc)
    session.add(
        AuditEvent(
            id=f"AUD-VER-{uuid.uuid4().hex[:8]}",
            org_id=auth.org_id,
            entity_type="document",
            entity_id=doc.id,
            event_type="document_verified_to_invoice",
            actor=auth.full_name,
            payload_json={"invoice_id": inv_id, "invoice_number": inv.invoice_number},
        )
    )
    match_summary = run_invoice_match(session, auth.org_id, inv, auth.full_name)
    doc_id_val = doc.id
    inv_id_val = inv.id
    session.commit()
    return {
        "document_id": doc_id_val,
        "invoice_id": inv_id_val,
        "pipeline_status": "completed",
        **match_summary,
    }


@router.post("/{doc_id}/retry", dependencies=[Depends(require_csrf)])
def retry_document_job(
    doc_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    doc = session.exec(
        select(Document).where(Document.id == doc_id, Document.org_id == auth.org_id)
    ).first()
    if doc is None:
        raise AppError(404, "DOCUMENT_NOT_FOUND", "Document not found.")
    if doc.scan_status == "quarantined":
        raise AppError(409, "DOCUMENT_QUARANTINED", "Quarantined documents cannot be retried.")

    job = DocumentJob(
        id=f"DJOB-{uuid.uuid4().hex[:8].upper()}",
        org_id=auth.org_id,
        document_id=doc.id,
        status="pending",
        attempts=1,
        max_attempts=3,
        idempotency_key=f"{doc.id}:retry:{uuid.uuid4().hex[:8]}",
    )
    session.add(job)
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(job)
    doc = process_document_job(session, S3StorageAdapter(settings), ClamAVScanner(settings), job)
    return _serialize_doc(doc)
