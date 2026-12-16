from __future__ import annotations

import os
import uuid

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.config import get_settings
from app.core.database import create_db_engine, get_session
from app.core.security import create_access_token, hash_password
from app.core.tenant import set_tenant_context
from app.main import create_app
from app.models.entities import OrganizationMembership, SessionFamily, User

POSTGRES_APP_URL = os.getenv(
    "POSTGRES_APP_URL",
    "postgresql+psycopg://ledgerloop_app:app_dev_password@127.0.0.1:55432/ledgerloop_erp",
)


def _pg_url() -> str | None:
    try:
        from sqlalchemy import text

        eng = create_db_engine(POSTGRES_APP_URL)
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        return POSTGRES_APP_URL
    except Exception:
        return None


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


@pytest.fixture()
def pg_client(monkeypatch):
    url = _pg_url()
    if not url:
        pytest.skip("PostgreSQL not configured")
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    engine = create_db_engine(url)
    app = create_app()

    def _override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = _override_session
    try:
        with TestClient(app) as client:
            yield client, engine
    finally:
        get_settings.cache_clear()


def test_erp_e_step0_settlement_evidence_and_duplicate_utr_validation(pg_client):
    client, engine = pg_client
    res = client.post(
        "/api/v1/auth/register-org",
        json={
            "organization_name": _uid("Step0E Org"),
            "email": f"{_uid('step0e')}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Step0E Admin",
        },
    )
    assert res.status_code in (200, 201), res.text
    reg = res.json()
    org_id = reg["organization"]["id"]
    get_settings().synthetic_demo_org_ids += "," + org_id
    csrf = client.cookies.get("ll_csrf_token") or ""
    setup = client.post("/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": csrf})
    assert setup.status_code == 200
    code = pyotp.TOTP(setup.json()["secret"]).now()
    en = client.post("/api/v1/auth/mfa/enable", headers={"X-CSRF-Token": csrf}, json={"code": code})
    assert en.status_code == 200
    csrf = client.cookies.get("ll_csrf_token") or csrf
    admin_jwt = client.cookies.get("ll_access_token")

    # Second checker user
    checker_id = _uid("USR")
    chk_sf = _uid("SF")
    with Session(engine) as s:
        s.add(
            User(
                id=checker_id,
                email=f"{_uid('chk')}@example.com",
                full_name="Checker",
                password_hash=hash_password("StrongPassword!123"),
                email_verified=True,
            )
        )
        s.flush()
        set_tenant_context(s, org_id)
        s.add(
            OrganizationMembership(
                id=_uid("MEM"),
                org_id=org_id,
                user_id=checker_id,
                role="CONTROLLER",
                status="active",
            )
        )
        s.add(SessionFamily(id=chk_sf, org_id=org_id, user_id=checker_id))
        s.commit()

    checker_jwt = create_access_token(
        settings=get_settings(),
        user_id=checker_id,
        org_id=org_id,
        role="CONTROLLER",
        family_id=chk_sf,
        mfa_verified=True,
    )
    client.cookies.set("ll_access_token", admin_jwt)

    # Create FY 2026-27 open periods (register-org already seeds COA)
    fy_res = client.post(
        "/api/v1/accounting/fiscal-years",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "FY26",
            "start_date": "2026-04-01",
            "end_date": "2027-03-31",
            "auto_generate_monthly": True,
        },
    )
    assert fy_res.status_code == 200, fy_res.text
    period_id = fy_res.json()["periods"][0]["id"]

    # Vendor with approved bank details
    v_res = client.post(
        "/api/v1/vendors",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "Step0E Supplier",
            "gstin": "27AABCU9603R1ZM",
            "pan": "AABCU9603R",
            "bank_account_number": "112233445566",
            "bank_ifsc": "HDFC0001122",
            "bank_beneficiary_name": "Step0E Supplier",
        },
    ).json()
    vid = v_res["id"]

    # Two approved invoices posted to GL
    inv_ids = []
    for idx in (1, 2):
        inv_res = client.post(
            "/api/v1/invoices",
            headers={"X-CSRF-Token": csrf},
            json={
                "invoice_number": _uid(f"INV{idx}"),
                "vendor_id": vid,
                "invoice_date": "2026-04-05T00:00:00Z",
                "due_date": "2026-05-05T00:00:00Z",
                "subtotal_paise": 100000,
                "tax_paise": 0,
                "items": [
                    {
                        "line_ref": "10",
                        "description": "Service",
                        "qty": 1,
                        "unit_price_paise": 100000,
                        "tax_paise": 0,
                    }
                ],
            },
        )
        assert inv_res.status_code in (200, 201), inv_res.text
        inv = inv_res.json()
        inv_id = inv["id"]
        with Session(engine) as s:
            set_tenant_context(s, org_id)
            from sqlmodel import select

            from app.models.entities import Invoice

            row = s.exec(
                select(Invoice).where(Invoice.org_id == org_id, Invoice.id == inv_id)
            ).one()
            row.verification_status = "verified"
            row.approval_status = "approved"
            s.add(row)
            s.commit()
        p_gl = client.post(
            f"/api/v1/invoices/{inv_id}/post-to-gl",
            headers={"X-CSRF-Token": csrf},
            json={
                "period_id": period_id,
                "transaction_date": "2026-04-10",
                "allow_synthetic_demo": True,
            },
        )
        assert p_gl.status_code == 200, p_gl.text
        inv_ids.append(inv_id)

    payables = client.get("/api/v1/payables").json()["items"]
    p1 = next(p for p in payables if p["invoice_id"] == inv_ids[0])
    p2 = next(p for p in payables if p["invoice_id"] == inv_ids[1])

    # Create, submit, authorize, export batch with 2 items
    batch_res = client.post(
        "/api/v1/payments",
        headers={"X-CSRF-Token": csrf},
        json={
            "currency": "INR",
            "items": [
                {"payable_id": p1["id"], "amount_paise": 100000},
                {"payable_id": p2["id"], "amount_paise": 100000},
            ],
        },
    )
    assert batch_res.status_code == 200, batch_res.text
    bid = batch_res.json()["id"]
    client.post(f"/api/v1/payments/{bid}/submit", headers={"X-CSRF-Token": csrf})
    client.cookies.set("ll_access_token", checker_jwt)
    client.post(f"/api/v1/payments/{bid}/authorize", headers={"X-CSRF-Token": csrf})
    client.post(f"/api/v1/payments/{bid}/export", headers={"X-CSRF-Token": csrf})

    detail = client.get(f"/api/v1/payments/{bid}").json()
    it1, it2 = detail["items"][0]["id"], detail["items"][1]["id"]

    # 1. Malformed short UTR rejected
    bad_utr = client.post(
        f"/api/v1/payments/{bid}/settlements",
        headers={"X-CSRF-Token": csrf},
        json={
            "payment_item_id": it1,
            "settlement_date": "2026-04-12",
            "utr_reference": "123",
            "confirmed_amount_paise": 100000,
            "period_id": period_id,
            "status": "verified",
        },
    )
    assert bad_utr.status_code == 422

    # 2. bank_confirmation without evidence_document_id rejected
    no_doc = client.post(
        f"/api/v1/payments/{bid}/settlements",
        headers={"X-CSRF-Token": csrf},
        json={
            "payment_item_id": it1,
            "settlement_date": "2026-04-12",
            "utr_reference": "UTRSTEP0E001",
            "confirmed_amount_paise": 100000,
            "period_id": period_id,
            "status": "verified",
            "evidence_type": "bank_confirmation",
        },
    )
    assert no_doc.status_code == 422

    # 3. Valid UTR settles item 1
    ok1 = client.post(
        f"/api/v1/payments/{bid}/settlements",
        headers={"X-CSRF-Token": csrf},
        json={
            "payment_item_id": it1,
            "settlement_date": "2026-04-12",
            "utr_reference": "UTRSTEP0E001",
            "confirmed_amount_paise": 100000,
            "period_id": period_id,
            "status": "verified",
        },
    )
    assert ok1.status_code == 200, ok1.text

    # 4. Reusing same UTR for item 2 rejected as DUPLICATE_UTR_REFERENCE
    dup_utr = client.post(
        f"/api/v1/payments/{bid}/settlements",
        headers={"X-CSRF-Token": csrf},
        json={
            "payment_item_id": it2,
            "settlement_date": "2026-04-12",
            "utr_reference": "UTRSTEP0E001",
            "confirmed_amount_paise": 100000,
            "period_id": period_id,
            "status": "verified",
        },
    )
    assert dup_utr.status_code == 409
