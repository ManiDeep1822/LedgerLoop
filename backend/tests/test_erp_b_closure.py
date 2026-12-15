"""Step 0 — ERP-B Closure Targeted Verification Tests."""

from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.auth import CSRF_COOKIE
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine, get_session
from app.core.tenant import set_tenant_context
from app.integrations.clamav import ClamAVScanner
from app.integrations.storage import S3StorageAdapter
from app.main import app
from app.models.entities import DocumentJob, DocumentVersion, POItem
from app.workers.document_worker import process_document_job
from tests.test_erp_b_master_documents import _make_text_pdf_bytes

POSTGRES_APP_URL = os.getenv(
    "POSTGRES_TEST_URL",
    "postgresql+psycopg://ledgerloop_app:app_dev_password@127.0.0.1:55432/ledgerloop_erp",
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


@pytest.fixture(scope="module")
def pg_app_engine():
    eng = create_db_engine(POSTGRES_APP_URL)
    yield eng
    eng.dispose()


@pytest.fixture()
def pg_client(pg_app_engine, monkeypatch):
    monkeypatch.setattr("app.main.init_db", lambda *a, **kw: None)
    monkeypatch.setattr("app.main.seed_demo_data", lambda *a, **kw: None)

    def _override():
        with Session(pg_app_engine) as s:
            yield s

    app.dependency_overrides[get_session] = _override
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _onboard_mfa(client: TestClient, slug: str) -> tuple[str, str]:
    reg = client.post(
        "/api/v1/auth/register-org",
        json={
            "organization_name": f"Closure {slug}",
            "full_name": f"Admin {slug}",
            "email": f"closure-{slug}@example.com",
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


def test_fail_closed_clamav_when_required_and_unreachable(pg_client: TestClient, pg_app_engine):
    # 1. Scanner unit check: clamav_required=True + unreachable port fails closed
    bad_settings = Settings(clamav_host="127.0.0.1", clamav_port=1, clamav_required=True)
    res = ClamAVScanner(bad_settings).scan_bytes(b"%PDF-1.4\nhello\n%%EOF")
    assert res.status == "failed"

    # 2. Pipeline check: when scan fails, job retries up to max_attempts then marks failed
    slug = _uid("clam")
    org_id, csrf = _onboard_mfa(pg_client, slug)
    pdf = _make_text_pdf_bytes(["Invoice Number: INV-CLAM-1", "Total: 1000.00"])
    up = pg_client.post(
        "/api/v1/documents/upload",
        files={"file": ("clam.pdf", pdf, "application/pdf")},
        data={"entity_type": "inbox", "process_now": "false"},
        headers={"X-CSRF-Token": csrf},
    )
    assert up.status_code == 201
    doc_id = up.json()["document"]["id"]
    with Session(pg_app_engine) as s:
        set_tenant_context(s, org_id)
        job = s.exec(select(DocumentJob).where(DocumentJob.document_id == doc_id)).first()
        assert job is not None
        job.attempts = job.max_attempts  # Exhaust retries
        s.add(job)
        s.commit()
        set_tenant_context(s, org_id)
        doc = process_document_job(
            s, S3StorageAdapter(get_settings()), ClamAVScanner(bad_settings), job
        )
        assert doc.scan_status == "failed"
        assert doc.pipeline_status == "failed"


def test_uncertain_extracted_fields_require_human_entry(pg_client: TestClient):
    slug = _uid("unc")
    _, csrf = _onboard_mfa(pg_client, slug)
    vnd = pg_client.post(
        "/api/v1/vendors",
        json={"name": "Uncertain Vendor", "gstin": "29ABCDE1234F1Z5"},
        headers={"X-CSRF-Token": csrf},
    ).json()

    # PDF with NO invoice_number and NO total
    pdf = _make_text_pdf_bytes(["MEMO ONLY", "No invoice number or total here"])
    up = pg_client.post(
        "/api/v1/documents/upload",
        files={"file": ("uncertain.pdf", pdf, "application/pdf")},
        data={"entity_type": "inbox", "process_now": "true"},
        headers={"X-CSRF-Token": csrf},
    )
    assert up.status_code == 201
    doc = up.json()["document"]
    assert doc["extracted_json"]["invoice_number"] is None
    assert doc["extracted_json"]["total_paise"] is None
    flagged = {f["field"] for f in doc["validation_findings_json"]}
    assert "invoice_number" in flagged
    assert "total_paise" in flagged

    # Attempting to verify with empty invoice_number is rejected (422)
    bad_ver = pg_client.post(
        f"/api/v1/documents/{doc['id']}/verify",
        json={
            "vendor_id": vnd["id"],
            "invoice_number": "",
            "invoice_date": "2026-12-01T00:00:00Z",
            "due_date": "2026-12-31T00:00:00Z",
            "items": [{"line_ref": "10", "qty": 1, "unit_price_paise": 100}],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_ver.status_code == 422


def test_preview_signed_url_isolation_and_idempotent_worker_restart(
    pg_client: TestClient, pg_app_engine
):
    slug = _uid("iso")
    org_id, csrf = _onboard_mfa(pg_client, slug)
    pdf = _make_text_pdf_bytes(["Invoice Number: INV-ISO-55", "Total: 2500.00"])
    up = pg_client.post(
        "/api/v1/documents/upload",
        files={"file": ("iso.pdf", pdf, "application/pdf")},
        data={"entity_type": "inbox", "process_now": "true"},
        headers={"X-CSRF-Token": csrf},
    )
    assert up.status_code == 201
    doc_id = up.json()["document"]["id"]

    # Presigned URL scopes strictly to org_id key prefix
    storage = S3StorageAdapter(get_settings())
    key = storage.build_tenant_key(org_id, doc_id, 1, up.json()["document"]["sha256_hash"])
    assert key.startswith(f"orgs/{org_id}/documents/{doc_id}/")
    if storage.is_s3_configured:
        url = storage.generate_presigned_url(key=key, expires_seconds=120)
        assert url and f"orgs/{org_id}/" in url

    # Cross-tenant preview blocked (404)
    with TestClient(app) as other:
        _onboard_mfa(other, _uid("oth"))
        assert other.get(f"/api/v1/documents/{doc_id}/content").status_code == 404

    # Idempotent re-processing of job does not duplicate DocumentVersion
    with Session(pg_app_engine) as s:
        set_tenant_context(s, org_id)
        job = s.exec(select(DocumentJob).where(DocumentJob.document_id == doc_id)).first()
        assert job is not None
        process_document_job(s, storage, ClamAVScanner(get_settings()), job)
        set_tenant_context(s, org_id)
        versions = s.exec(
            select(DocumentVersion).where(DocumentVersion.document_id == doc_id)
        ).all()
        assert len(versions) == 1


def test_aggregate_received_invoiced_and_concurrent_receipt_invoice(
    pg_client: TestClient, pg_app_engine
):
    slug = _uid("agg")
    org_id, csrf = _onboard_mfa(pg_client, slug)
    vnd = pg_client.post(
        "/api/v1/vendors",
        json={"name": "Aggregate Vendor", "gstin": "29ABCDE1234F1Z5"},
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
                    "description": "Units",
                    "ordered_qty": 100,
                    "unit_price_paise": 10000,
                    "tax_bps": 1800,
                }
            ],
        },
        headers={"X-CSRF-Token": csrf},
    ).json()

    # Concurrent partial receipt (40) + partial invoice (40)
    cookies = dict(pg_client.cookies)

    def _do_grn() -> int:
        with TestClient(app) as c:
            for k, v in cookies.items():
                c.cookies.set(k, v)
            return c.post(
                "/api/v1/procurement/goods-receipts",
                json={"po_id": po["id"], "items": [{"line_ref": "10", "received_qty": 40}]},
                headers={"X-CSRF-Token": csrf},
            ).status_code

    def _do_inv(idx: int) -> int:
        with TestClient(app) as c:
            for k, v in cookies.items():
                c.cookies.set(k, v)
            return c.post(
                "/api/v1/invoices",
                json={
                    "vendor_id": vnd["id"],
                    "po_id": po["id"],
                    "invoice_number": f"INV-AGG-{idx}-{slug}",
                    "invoice_date": "2026-12-01T00:00:00Z",
                    "due_date": "2026-12-30T00:00:00Z",
                    "items": [
                        {
                            "line_ref": "10",
                            "description": "Units",
                            "qty": 40,
                            "unit_price_paise": 10000,
                            "tax_paise": 72000,
                        }
                    ],
                },
                headers={"X-CSRF-Token": csrf},
            ).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        f1 = pool.submit(_do_grn)
        f2 = pool.submit(_do_grn)
        f3 = pool.submit(_do_inv, 1)
        f4 = pool.submit(_do_inv, 2)
        assert f1.result() == 201
        assert f2.result() == 201
        assert f3.result() == 201
        assert f4.result() == 201

    with Session(pg_app_engine) as s:
        set_tenant_context(s, org_id)
        po_item = s.exec(select(POItem).where(POItem.po_id == po["id"])).one()
        assert po_item.received_qty == 80
