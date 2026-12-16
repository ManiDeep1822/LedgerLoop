from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime

from PIL import Image, ImageDraw
from sqlmodel import Session, select

from app.core.config import Settings
from app.core.tenant import set_tenant_context
from app.integrations.clamav import ClamAVScanner
from app.integrations.storage import S3StorageAdapter, compute_sha256
from app.models.entities import Document, DocumentJob, DocumentVersion, Invoice, PurchaseOrder
from app.workers.document_worker import process_document_job

WATERMARK = "DEMONSTRATION / NOT VALID FOR PAYMENT OR TAX FILING"


def _build_minimal_pdf(lines: list[str]) -> bytes:
    """Build a valid single-page PDF 1.4 readable by pdfplumber without extra dependencies."""
    text_cmds = ["BT", "/F1 10 Tf", "40 760 Td", "14 TL"]
    for line in lines[:42]:
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        text_cmds.append(f"({safe}) Tj T*")
    text_cmds.append("ET")
    stream = "\n".join(text_cmds).encode("latin-1", errors="replace")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("ascii")
        + stream
        + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(out)


def _build_invoice_image(lines: list[str], fmt: str = "PNG") -> bytes:
    img = Image.new("RGB", (900, 620), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = 24
    for idx, line in enumerate(lines[:18]):
        color = (180, 30, 30) if idx == 0 else (25, 28, 35)
        draw.text((30, y), line, fill=color)
        y += 28
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _build_scanned_pdf(lines: list[str]) -> bytes:
    img = Image.open(io.BytesIO(_build_invoice_image(lines, fmt="PNG"))).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=150.0)
    return buf.getvalue()


def ensure_documents(
    session: Session,
    *,
    settings: Settings,
    org_id: str,
    invoices: list[Invoice],
    pos: list[PurchaseOrder],
    target_count: int,
    admin_user_id: str,
) -> int:
    """Generate >= target_count watermarked documents in MinIO & process representative subset."""
    set_tenant_context(session, org_id)
    existing = session.exec(select(Document).where(Document.org_id == org_id)).all()
    if len(existing) >= target_count:
        return len(existing)

    storage = S3StorageAdapter(settings)
    scanner = ClamAVScanner(settings)
    now = datetime.now(UTC)
    created = len(existing)

    tag = org_id[-4:].upper()
    # Pair documents with invoices & POs
    for idx in range(created + 1, target_count + 1):
        inv = invoices[(idx - 1) % len(invoices)] if invoices else None
        po = pos[(idx - 1) % len(pos)] if pos else None
        doc_id = f"DOC-{tag}-{idx:05d}"

        mod = idx % 10
        if mod in (0, 1, 2, 3):
            ext, ctype, kind = "pdf", "application/pdf", "Supplier Invoice PDF"
            lines = [
                WATERMARK,
                f"Document: {kind} ({doc_id})",
                f"Invoice Number: {inv.invoice_number if inv else doc_id}",
                f"Date: {inv.invoice_date.date().isoformat() if inv else '2026-06-15'}",
                "Company: Acme Distribution Pvt. Ltd. — DEMO | Hyderabad",
                f"Vendor ID: {inv.vendor_id if inv else 'VND-DEMO-0001'}",
                f"Subtotal INR: {(inv.subtotal_paise / 100):.2f}"
                if inv
                else "Subtotal INR: 10000.00",
                f"Tax INR: {(inv.tax_paise / 100):.2f}" if inv else "Tax INR: 1800.00",
                f"Total INR: {(inv.total_paise / 100):.2f}" if inv else "Total INR: 11800.00",
            ]
            data = _build_minimal_pdf(lines)
            entity_type = "invoice"
            entity_id = inv.id if inv else None
        elif mod == 4:
            ext, ctype, kind = "pdf", "application/pdf", "Scanned Invoice PDF"
            lines = [
                WATERMARK,
                f"Invoice Number: {inv.invoice_number if inv else doc_id}",
                f"Date: {inv.invoice_date.date().isoformat() if inv else '2026-07-10'}",
                f"Total INR: {(inv.total_paise / 100):.2f}" if inv else "Total INR: 11800.00",
            ]
            data = _build_scanned_pdf(lines)
            entity_type = "invoice"
            entity_id = inv.id if inv else None
        elif mod in (5, 6):
            fmt = "PNG" if mod == 5 else "JPEG"
            ext = "png" if mod == 5 else "jpg"
            ctype = f"image/{ext if ext != 'jpg' else 'jpeg'}"
            lines = [
                WATERMARK,
                f"Invoice Number: {inv.invoice_number if inv else doc_id}",
                f"Vendor: {inv.vendor_id if inv else 'VND-DEMO-0001'}",
                f"Total INR: {(inv.total_paise / 100):.2f}" if inv else "Total INR: 11800.00",
            ]
            data = _build_invoice_image(lines, fmt=fmt)
            entity_type = "invoice"
            entity_id = inv.id if inv else None
        elif mod == 7:
            ext, ctype = "pdf", "application/pdf"
            lines = [
                WATERMARK,
                f"Purchase Order: {po.po_number if po else doc_id}",
                f"Total INR: {(po.total_paise / 100):.2f}" if po else "Total INR: 25000.00",
            ]
            data = _build_minimal_pdf(lines)
            entity_type = "purchase_order"
            entity_id = po.id if po else None
        elif mod == 8:
            ext, ctype = "csv", "text/csv"
            csv_txt = (
                f"# {WATERMARK}\n"
                "invoice_number,vendor_id,subtotal_inr,tax_inr,total_inr\n"
                f"{inv.invoice_number if inv else doc_id},"
                f"{inv.vendor_id if inv else 'VND-DEMO-0001'},"
                f"{(inv.subtotal_paise / 100):.2f},{(inv.tax_paise / 100):.2f},"
                f"{(inv.total_paise / 100):.2f}\n"
            )
            data = csv_txt.encode("utf-8")
            entity_type = "inbox"
            entity_id = None
        else:
            ext, ctype = "pdf", "application/pdf"
            lines = [
                WATERMARK,
                f"Synthetic Settlement Advice / Credit Note ({doc_id})",
                f"Reference Invoice: {inv.invoice_number if inv else doc_id}",
                f"Amount INR: {(inv.total_paise / 100):.2f}" if inv else "Amount INR: 11800.00",
            ]
            data = _build_minimal_pdf(lines)
            entity_type = "invoice"
            entity_id = inv.id if inv else None

        sha = compute_sha256(data)
        stored = storage.put_bytes(
            org_id=org_id,
            doc_id=doc_id,
            version=1,
            data=data,
            content_type=ctype,
        )
        run_live_pipeline = idx <= 15
        doc = Document(
            id=doc_id,
            org_id=org_id,
            entity_type=entity_type,
            entity_id=entity_id,
            filename=f"{doc_id.lower()}.{ext}",
            content_type=ctype,
            size_bytes=len(data),
            sha256_hash=sha,
            storage_bucket=stored.bucket,
            storage_key=stored.key,
            current_version=1,
            scan_status="pending" if run_live_pipeline else "clean",
            pipeline_status="pending" if run_live_pipeline else "completed",
            extraction_method="none"
            if run_live_pipeline
            else ("pdfplumber" if ext == "pdf" else ext),
            extraction_confidence=None if run_live_pipeline else 0.94,
            extracted_json={}
            if run_live_pipeline
            else {
                "invoice_number": inv.invoice_number if inv else doc_id,
                "total_paise": inv.total_paise if inv else 1180000,
                "watermark": WATERMARK,
            },
            uploaded_by_user_id=admin_user_id,
            verified_by_user_id=None if run_live_pipeline else admin_user_id,
            verified_at=None if run_live_pipeline else now,
            created_at=now,
            updated_at=now,
        )
        session.add(doc)
        session.flush()
        session.add(
            DocumentVersion(
                id=f"DOCV-{tag}-{idx:05d}",
                org_id=org_id,
                document_id=doc_id,
                version_number=1,
                sha256_hash=sha,
                storage_key=stored.key,
                size_bytes=len(data),
                uploaded_by_user_id=admin_user_id,
                created_at=now,
            )
        )
        job = DocumentJob(
            id=f"DJOB-{tag}-{idx:05d}",
            org_id=org_id,
            document_id=doc_id,
            status="pending" if run_live_pipeline else "completed",
            attempts=0 if run_live_pipeline else 1,
            idempotency_key=f"demo-seed:{doc_id}:v1:{uuid.uuid4().hex[:6]}",
            created_at=now,
            updated_at=now,
        )
        session.add(job)
        session.flush()

        if run_live_pipeline:
            process_document_job(session, storage, scanner, job)

        if idx % 50 == 0:
            session.commit()
            set_tenant_context(session, org_id)

    session.commit()
    set_tenant_context(session, org_id)
    return target_count
