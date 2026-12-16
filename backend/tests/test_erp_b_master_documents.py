"""ERP-B Master Data, Procurement, S3/MinIO Storage, ClamAV/OCR Pipeline & RLS Tests."""

from __future__ import annotations

import io
import os
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlmodel import Session, select

from app.core.auth import CSRF_COOKIE
from app.core.config import get_settings
from app.core.database import create_db_engine, get_session
from app.core.tenant import set_tenant_context
from app.integrations.clamav import EICAR_TEST_SIGNATURE, ClamAVScanner
from app.integrations.storage import S3StorageAdapter
from app.main import app
from app.models.entities import Document, DocumentJob
from app.workers.document_worker import claim_next_job, process_document_job

POSTGRES_APP_URL = os.getenv(
    "POSTGRES_TEST_URL",
    "postgresql+psycopg://ledgerloop_app:app_dev_password@127.0.0.1:55432/ledgerloop_erp",
)
POSTGRES_MIGRATOR_URL = os.getenv(
    "POSTGRES_MIGRATION_URL",
    "postgresql+psycopg://ledgerloop_migrator:migrator_dev_password@127.0.0.1:55432/ledgerloop_erp",
)


def _pg_ready() -> bool:
    try:
        eng = create_db_engine(POSTGRES_APP_URL)
        with eng.connect() as c:
            c.execute(text("SELECT 1"))
        eng.dispose()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _pg_ready(), reason="PostgreSQL 16 not reachable on 127.0.0.1:55432"
)


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _make_text_pdf_bytes(lines: list[str]) -> bytes:
    """Build a minimal valid text-based PDF readable by pdfplumber."""
    stream_lines = ["BT", "/F1 12 Tf", "72 740 Td"]
    for idx, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx > 0:
            stream_lines.append("0 -18 Td")
        stream_lines.append(f"({escaped}) Tj")
    stream_lines.append("ET")
    stream = "\n".join(stream_lines).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
        ),
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode() + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
    )
    return bytes(out)


def _make_invoice_png_bytes(text_lines: list[str]) -> bytes:
    img = Image.new("RGB", (900, 400), color="white")
    draw = ImageDraw.Draw(img)
    y = 40
    for line in text_lines:
        draw.text((40, y), line, fill="black")
        y += 45
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def pg_engines():
    app_engine = create_db_engine(POSTGRES_APP_URL)
    mig_engine = create_db_engine(POSTGRES_MIGRATOR_URL)
    yield app_engine, mig_engine
    app_engine.dispose()
    mig_engine.dispose()


def _onboard_with_mfa(client: TestClient, slug: str, email: str) -> tuple[str, str]:
    reg = client.post(
        "/api/v1/auth/register-org",
        json={
            "organization_name": f"Org {slug}",
            "full_name": f"Admin {slug}",
            "email": email,
            "password": "StrongPass123!",
        },
    )
    assert reg.status_code in (200, 201), reg.text
    org_id = reg.json()["organization"]["id"]
    csrf = client.cookies.get(CSRF_COOKIE)
    sec = client.post("/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": csrf}).json()["secret"]
    en = client.post(
        "/api/v1/auth/mfa/enable",
        json={"code": pyotp.TOTP(sec).now()},
        headers={"X-CSRF-Token": csrf},
    )
    assert en.status_code == 200
    return org_id, client.cookies.get(CSRF_COOKIE)


@pytest.fixture()
def pg_client(pg_engines, monkeypatch):
    app_engine, _ = pg_engines
    monkeypatch.setattr("app.main.init_db", lambda *a, **kw: None)
    monkeypatch.setattr("app.main.seed_demo_data", lambda *a, **kw: None)

    def _override():
        with Session(app_engine) as s:
            yield s

    app.dependency_overrides[get_session] = _override
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_erp_b_alembic_and_rls_on_new_tables(pg_engines):
    app_engine, mig_engine = pg_engines
    with mig_engine.connect() as conn:
        ver = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert ver in (
            "0002_erp_b",
            "0003_erp_c",
            "0004_erp_d",
            "0005_erp_e",
            "0006_erp_f",
            "0007_erp_g",
            "0008_erp_h",
        )
        rls_count = conn.execute(
            text("SELECT count(*) FROM pg_tables WHERE schemaname='public' AND rowsecurity=true")
        ).scalar_one()
        assert rls_count >= 20

    # Missing tenant context fails closed on new documents table
    with Session(app_engine) as s:
        assert s.exec(select(Document)).all() == []
        s.add(
            Document(
                id=_uid("DOC"),
                org_id=_uid("org"),
                filename="x.pdf",
                content_type="application/pdf",
                size_bytes=10,
                sha256_hash="0" * 64,
                storage_bucket="ledgerloop-docs",
                storage_key="bad/key",
            )
        )
        with pytest.raises(ProgrammingError):
            s.commit()
        s.rollback()


def test_vendor_crud_masking_archival_and_maker_checker_bank_change(pg_client: TestClient):
    slug = _uid("vnd")
    _, csrf = _onboard_with_mfa(pg_client, slug, f"admin-{slug}@example.com")

    # Create vendor with sensitive PAN & Bank account
    v_resp = pg_client.post(
        "/api/v1/vendors",
        json={
            "name": "Apex Logistics Pvt Ltd",
            "vendor_code": f"APEX-{slug[-4:]}",
            "gstin": "29ABCDE1234F1Z5",
            "pan": "ZZZPQ9876K",
            "bank_account_number": "998877665544",
            "bank_ifsc": "HDFC0001234",
            "msme_category": "small",
            "msme_verified": True,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert v_resp.status_code == 201, v_resp.text
    v_data = v_resp.json()
    assert v_data["pan_masked"] == "******876K"
    assert v_data["bank_account_masked"] == "********5544"
    assert "ZZZPQ9876K" not in str(v_data)
    assert "998877665544" not in str(v_data)
    assert "pan_encrypted" not in v_data
    assert "bank_account_encrypted" not in v_data
    vendor_id = v_data["id"]

    # Request bank change -> requester cannot approve own request (maker-checker)
    bcr = pg_client.post(
        f"/api/v1/vendors/{vendor_id}/bank-change-requests",
        json={
            "bank_account_number": "112233445566",
            "bank_ifsc": "ICIC0009999",
            "beneficiary_name": "Apex Logistics",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert bcr.status_code == 201
    req_id = bcr.json()["id"]
    rev_self = pg_client.post(
        f"/api/v1/vendors/{vendor_id}/bank-change-requests/{req_id}/review",
        json={"decision": "approve"},
        headers={"X-CSRF-Token": csrf},
    )
    assert rev_self.status_code == 403

    # Invite second FINANCE_ADMIN to approve bank change
    inv = pg_client.post(
        "/api/v1/orgs/invitations",
        json={"email": f"checker-{slug}@example.com", "role": "FINANCE_ADMIN"},
        headers={"X-CSRF-Token": csrf},
    )
    assert inv.status_code == 201
    inv_tok = inv.json()["dev_invite_token"]
    with TestClient(app) as checker_client:
        assert (
            checker_client.post(
                "/api/v1/orgs/invitations/accept",
                json={
                    "token": inv_tok,
                    "full_name": "Checker Admin",
                    "password": "StrongPass123!",
                },
            ).status_code
            == 200
        )
        checker_client.post(
            "/api/v1/auth/login",
            json={"email": f"checker-{slug}@example.com", "password": "StrongPass123!"},
        )
        c_csrf = checker_client.cookies.get(CSRF_COOKIE)
        c_sec = checker_client.post(
            "/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": c_csrf}
        ).json()["secret"]
        checker_client.post(
            "/api/v1/auth/mfa/enable",
            json={"code": pyotp.TOTP(c_sec).now()},
            headers={"X-CSRF-Token": c_csrf},
        )
        c_csrf = checker_client.cookies.get(CSRF_COOKIE)
        rev_ok = checker_client.post(
            f"/api/v1/vendors/{vendor_id}/bank-change-requests/{req_id}/review",
            json={"decision": "approve", "note": "Verified cancelled cheque"},
            headers={"X-CSRF-Token": c_csrf},
        )
        assert rev_ok.status_code == 200
        assert rev_ok.json()["status"] == "approved"

    # Active bank account is now updated & masked
    detail = pg_client.get(f"/api/v1/vendors/{vendor_id}").json()
    assert detail["vendor"]["bank_account_masked"] == "********5566"

    # Archive & reactivate
    assert (
        pg_client.post(
            f"/api/v1/vendors/{vendor_id}/archive", headers={"X-CSRF-Token": csrf}
        ).json()["active"]
        is False
    )
    assert (
        pg_client.post(
            f"/api/v1/vendors/{vendor_id}/activate", headers={"X-CSRF-Token": csrf}
        ).json()["active"]
        is True
    )


def test_po_lifecycle_partial_grn_and_concurrent_over_receipt(pg_client: TestClient, pg_engines):
    slug = _uid("po")
    _, csrf = _onboard_with_mfa(pg_client, slug, f"po-{slug}@example.com")
    vnd = pg_client.post(
        "/api/v1/vendors",
        json={"name": "PO Vendor", "gstin": "29ABCDE1234F1Z5"},
        headers={"X-CSRF-Token": csrf},
    ).json()

    # Create draft PO -> edit allowed -> issue PO -> edit rejected (409)
    po = pg_client.post(
        "/api/v1/procurement/purchase-orders",
        json={
            "vendor_id": vnd["id"],
            "status": "draft",
            "items": [
                {
                    "line_ref": "10",
                    "description": "Server Rack",
                    "ordered_qty": 10,
                    "unit_price_paise": 100000,
                    "tax_bps": 1800,
                }
            ],
        },
        headers={"X-CSRF-Token": csrf},
    ).json()
    assert po["total_paise"] == 1180000

    assert (
        pg_client.patch(
            f"/api/v1/procurement/purchase-orders/{po['id']}",
            json={"notes": "Updated draft"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    assert (
        pg_client.post(
            f"/api/v1/procurement/purchase-orders/{po['id']}/issue",
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    assert (
        pg_client.patch(
            f"/api/v1/procurement/purchase-orders/{po['id']}",
            json={"notes": "Unauthorized edit after issue"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 409
    )

    # Partial GRN (6 of 10)
    grn1 = pg_client.post(
        "/api/v1/procurement/goods-receipts",
        json={"po_id": po["id"], "items": [{"line_ref": "10", "received_qty": 6}]},
        headers={"X-CSRF-Token": csrf},
    )
    assert grn1.status_code == 201
    assert grn1.json()["po_status"] == "partially_received"

    # Over-receipt (5 more when only 4 remain) -> 409
    grn_over = pg_client.post(
        "/api/v1/procurement/goods-receipts",
        json={"po_id": po["id"], "items": [{"line_ref": "10", "received_qty": 5}]},
        headers={"X-CSRF-Token": csrf},
    )
    assert grn_over.status_code == 409

    # Concurrent GRN race: two threads try to receive remaining 4 units simultaneously
    cookies = dict(pg_client.cookies)

    def _receive_4() -> int:
        with TestClient(app) as c:
            for k, v in cookies.items():
                c.cookies.set(k, v)
            r = c.post(
                "/api/v1/procurement/goods-receipts",
                json={"po_id": po["id"], "items": [{"line_ref": "10", "received_qty": 4}]},
                headers={"X-CSRF-Token": csrf},
            )
            return r.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: _receive_4(), range(2)))
    assert sorted(results) == [201, 409]


def test_document_pipeline_pdf_csv_malware_ocr_and_three_way_match(
    pg_client: TestClient, pg_engines
):
    app_engine, _ = pg_engines
    slug = _uid("doc")
    org_id, csrf = _onboard_with_mfa(pg_client, slug, f"doc-{slug}@example.com")
    vnd = pg_client.post(
        "/api/v1/vendors",
        json={"name": "Doc Vendor", "gstin": "29ABCDE1234F1Z5"},
        headers={"X-CSRF-Token": csrf},
    ).json()
    po = pg_client.post(
        "/api/v1/procurement/purchase-orders",
        json={
            "vendor_id": vnd["id"],
            "status": "issued",
            "items": [
                {
                    "line_ref": "10",
                    "description": "Freight Lot",
                    "ordered_qty": 100,
                    "unit_price_paise": 100000,
                    "tax_bps": 1800,
                }
            ],
        },
        headers={"X-CSRF-Token": csrf},
    ).json()
    pg_client.post(
        "/api/v1/procurement/goods-receipts",
        json={"po_id": po["id"], "items": [{"line_ref": "10", "received_qty": 100}]},
        headers={"X-CSRF-Token": csrf},
    )

    # 1. Text PDF upload -> pdfplumber extraction -> human verification -> 3-way match
    pdf_bytes = _make_text_pdf_bytes(
        [
            "TAX INVOICE",
            "Invoice Number: INV-PDF-901",
            "Invoice Date: 2026-12-01",
            "Due Date: 2026-12-31",
            "Total Amount: 141600.00",
        ]
    )
    up_pdf = pg_client.post(
        "/api/v1/documents/upload",
        files={"file": ("invoice_901.pdf", pdf_bytes, "application/pdf")},
        data={"entity_type": "inbox", "process_now": "true"},
        headers={"X-CSRF-Token": csrf},
    )
    assert up_pdf.status_code == 201, up_pdf.text
    doc_pdf = up_pdf.json()["document"]
    assert doc_pdf["extraction_method"] == "pdfplumber"
    assert doc_pdf["extracted_json"]["invoice_number"] == "INV-PDF-901"
    assert doc_pdf["pipeline_status"] == "awaiting_verification"

    # Duplicate SHA-256 upload flags duplicate_of
    up_dup = pg_client.post(
        "/api/v1/documents/upload",
        files={"file": ("invoice_901_copy.pdf", pdf_bytes, "application/pdf")},
        data={"entity_type": "inbox", "process_now": "true"},
        headers={"X-CSRF-Token": csrf},
    )
    assert up_dup.status_code == 201
    assert up_dup.json()["duplicate_of"] == doc_pdf["id"]

    # Human verification creates invoice & runs 3-way match (rate discrepancy opens ExceptionCase)
    ver = pg_client.post(
        f"/api/v1/documents/{doc_pdf['id']}/verify",
        json={
            "vendor_id": vnd["id"],
            "po_id": po["id"],
            "invoice_number": "INV-PDF-901",
            "invoice_date": "2026-12-01T00:00:00Z",
            "due_date": "2026-12-31T00:00:00Z",
            "items": [
                {
                    "line_ref": "10",
                    "description": "Freight Lot",
                    "qty": 100,
                    "unit_price_paise": 120000,
                    "tax_paise": 2160000,
                }
            ],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert ver.status_code == 200, ver.text
    assert ver.json()["exception_case_id"] is not None

    # 2. CSV import upload
    csv_bytes = (
        b"invoice_number,invoice_date,due_date,line_ref,description,qty,unit_price_paise,tax_paise\n"
        b"INV-CSV-77,2026-12-02,2026-12-20,10,Steel Bolts,10,5000,9000\n"
    )
    up_csv = pg_client.post(
        "/api/v1/documents/upload",
        files={"file": ("inv77.csv", csv_bytes, "text/csv")},
        data={"entity_type": "inbox", "process_now": "true"},
        headers={"X-CSRF-Token": csrf},
    )
    assert up_csv.status_code == 201
    assert up_csv.json()["document"]["extraction_method"] == "csv"
    assert up_csv.json()["document"]["extracted_json"]["invoice_number"] == "INV-CSV-77"

    # 3. Malformed file signature rejected (400)
    bad_up = pg_client.post(
        "/api/v1/documents/upload",
        files={"file": ("fake.pdf", b"MZ\x90\x00not_a_pdf", "application/pdf")},
        data={"entity_type": "inbox"},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_up.status_code == 400

    # 4. EICAR malware quarantine test
    eicar_pdf = b"%PDF-1.4\n" + EICAR_TEST_SIGNATURE + b"\n%%EOF"
    up_mal = pg_client.post(
        "/api/v1/documents/upload",
        files={"file": ("eicar.pdf", eicar_pdf, "application/pdf")},
        data={"entity_type": "inbox", "process_now": "true"},
        headers={"X-CSRF-Token": csrf},
    )
    assert up_mal.status_code == 201
    mal_doc = up_mal.json()["document"]
    assert mal_doc["scan_status"] == "quarantined"
    assert mal_doc["pipeline_status"] == "quarantined"
    assert pg_client.get(f"/api/v1/documents/{mal_doc['id']}/content").status_code == 403
    assert (
        pg_client.post(
            f"/api/v1/documents/{mal_doc['id']}/verify",
            json={
                "vendor_id": vnd["id"],
                "invoice_number": "BAD",
                "invoice_date": "2026-12-01T00:00:00Z",
                "due_date": "2026-12-31T00:00:00Z",
                "items": [{"line_ref": "10", "qty": 1, "unit_price_paise": 100}],
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 409
    )

    # 5. Cross-tenant document access denied (404)
    with TestClient(app) as other_client:
        _onboard_with_mfa(other_client, _uid("other"), f"other-{_uid('u')}@example.com")
        assert other_client.get(f"/api/v1/documents/{doc_pdf['id']}").status_code == 404
        assert other_client.get(f"/api/v1/documents/{doc_pdf['id']}/content").status_code == 404

    # 6. Worker lease expiration recovery test
    up_deferred = pg_client.post(
        "/api/v1/documents/upload",
        files={"file": ("deferred.pdf", pdf_bytes, "application/pdf")},
        data={"entity_type": "inbox", "process_now": "false"},
        headers={"X-CSRF-Token": csrf},
    )
    assert up_deferred.status_code == 201
    def_doc_id = up_deferred.json()["document"]["id"]
    with Session(app_engine) as s:
        set_tenant_context(s, org_id)
        job = s.exec(select(DocumentJob).where(DocumentJob.document_id == def_doc_id)).first()
        assert job is not None
        job_id = job.id
        job.status = "processing"
        job.lease_owner = "dead-worker"
        job.lease_expires_at = datetime.now(UTC) - timedelta(minutes=5)
        s.add(job)
        s.commit()

        set_tenant_context(s, org_id)
        reclaimed = claim_next_job(s, "recovered-worker")
        assert reclaimed is not None and reclaimed.id == job_id
        processed_doc = process_document_job(
            s, S3StorageAdapter(get_settings()), ClamAVScanner(get_settings()), reclaimed
        )
        assert processed_doc.pipeline_status == "awaiting_verification"

    # 7. Image OCR test (runs when tesseract binary is installed, e.g. inside Docker container)
    if shutil.which("tesseract"):
        png_bytes = _make_invoice_png_bytes(["Invoice No: INV-IMG-55", "Total: 5900.00"])
        up_img = pg_client.post(
            "/api/v1/documents/upload",
            files={"file": ("scan.png", png_bytes, "image/png")},
            data={"entity_type": "inbox", "process_now": "true"},
            headers={"X-CSRF-Token": csrf},
        )
        assert up_img.status_code == 201
        assert up_img.json()["document"]["extraction_method"] == "tesseract_ocr"
