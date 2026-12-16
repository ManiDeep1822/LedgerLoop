from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session

from app.core.config import get_settings
from app.core.database import create_db_engine, get_session
from app.core.errors import AppError
from app.core.security import create_access_token, hash_password
from app.core.tenant import set_tenant_context
from app.integrations.hindsight import HindsightAdapter
from app.main import create_app
from app.models.entities import OrganizationMembership, SessionFamily, User
from app.services.memory import get_tenant_bank_id
from app.services.receivables import allocate_receipt_to_receivables
from app.services.reconciliation import recall_reconciliation_precedents

POSTGRES_APP_URL = os.getenv(
    "POSTGRES_APP_URL",
    "postgresql+psycopg://ledgerloop_app:app_dev_password@127.0.0.1:55432/ledgerloop_erp",
)


def _postgres_available() -> bool:
    try:
        eng = create_db_engine(POSTGRES_APP_URL)
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        eng.dispose()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _postgres_available(),
    reason="Live PostgreSQL 16 instance not reachable on 127.0.0.1:55432",
)


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


@pytest.fixture()
def pg_client(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", POSTGRES_APP_URL)
    get_settings.cache_clear()
    engine = create_db_engine(POSTGRES_APP_URL)
    app = create_app()

    def _override_session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _override_session
    with TestClient(app) as client:
        yield client, engine
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def test_erp_f_step0_concurrent_receipt_auth_and_live_hindsight_recon(pg_client):
    client, engine = pg_client
    res = client.post(
        "/api/v1/auth/register-org",
        json={
            "organization_name": _uid("Step0F Org"),
            "full_name": "Step0F Admin",
            "email": f"{_uid('step0f')}@example.com",
            "password": "StrongPassword!123",
        },
    )
    assert res.status_code in (200, 201), res.text
    org_id = res.json()["organization"]["id"]
    admin_id = res.json()["user"]["id"]
    csrf = client.cookies.get("ll_csrf_token") or ""
    setup = client.post("/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": csrf})
    code = pyotp.TOTP(setup.json()["secret"]).now()
    en = client.post("/api/v1/auth/mfa/enable", headers={"X-CSRF-Token": csrf}, json={"code": code})
    assert en.status_code == 200
    csrf = client.cookies.get("ll_csrf_token") or csrf
    admin_jwt = client.cookies.get("ll_access_token")

    # Add AP_ANALYST (unauthorized for recon confirm)
    analyst_id = _uid("USR")
    sf_id = _uid("SF")
    with Session(engine) as s:
        s.add(
            User(
                id=analyst_id,
                email=f"{_uid('anl')}@example.com",
                full_name="Analyst",
                password_hash=hash_password("Pass!12345"),
                email_verified=True,
            )
        )
        s.flush()
        set_tenant_context(s, org_id)
        s.add(
            OrganizationMembership(
                id=_uid("MEM"),
                org_id=org_id,
                user_id=analyst_id,
                role="AP_ANALYST",
                status="active",
            )
        )
        s.add(SessionFamily(id=sf_id, org_id=org_id, user_id=analyst_id))
        s.commit()
    analyst_jwt = create_access_token(
        settings=get_settings(),
        user_id=analyst_id,
        org_id=org_id,
        role="AP_ANALYST",
        family_id=sf_id,
        mfa_verified=False,
    )

    fy = client.post(
        "/api/v1/accounting/fiscal-years",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "FY26",
            "start_date": "2026-04-01",
            "end_date": "2027-03-31",
            "auto_generate_monthly": True,
        },
    ).json()
    period_id = fy["periods"][0]["id"]

    # 1. Customer -> AR Invoice -> Approve -> Recognize -> Advance Receipt -> Concurrent Allocate
    cust = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": csrf},
        json={"customer_code": "C-STEP0F", "legal_name": "Step0F Buyer"},
    ).json()
    from app.services.tax import compute_gstin_check_digit

    org_gstin = "27BBBCD5678G1Z" + compute_gstin_check_digit("27BBBCD5678G1Z")
    r_reg = client.post(
        "/api/v1/tax/registrations",
        headers={"X-CSRF-Token": csrf},
        json={
            "location_name": "HQ",
            "gstin": org_gstin,
            "pan_masked": "******678G",
            "is_primary": True,
        },
    )
    assert r_reg.status_code == 200, r_reg.text
    r_boot = client.post("/api/v1/tax/rules/bootstrap", headers={"X-CSRF-Token": csrf})
    assert r_boot.status_code == 200, r_boot.text
    inv = client.post(
        "/api/v1/ar/invoices",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_id": cust["id"],
            "invoice_number": "AR-STEP0F-1",
            "invoice_date": "2026-04-05",
            "due_date": "2026-05-05",
            "hsn_sac_code": "4901",
            "place_of_supply_state": "27",
            "items": [{"line_ref": "10", "description": "SaaS", "unit_price_paise": 100000}],
        },
    ).json()
    get_settings().synthetic_demo_org_ids += f",{org_id}"
    client.post(
        f"/api/v1/ar/invoices/{inv['id']}/compute-tax",
        headers={"X-CSRF-Token": csrf},
        json={"allow_synthetic_demo": True},
    )
    client.post(f"/api/v1/ar/invoices/{inv['id']}/approve", headers={"X-CSRF-Token": csrf})
    rec = client.post(
        f"/api/v1/ar/invoices/{inv['id']}/recognize-revenue",
        headers={"X-CSRF-Token": csrf},
        json={"period_id": period_id, "allow_synthetic_demo": True},
    ).json()
    rcpt = client.post(
        "/api/v1/ar/receipts",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_id": cust["id"],
            "receipt_number": "RCPT-ADV-1",
            "receipt_date": "2026-04-08",
            "amount_paise": 100000,
            "period_id": period_id,
            "is_advance": True,
        },
    ).json()

    def _alloc(_):
        with Session(engine) as s:
            set_tenant_context(s, org_id)
            try:
                allocate_receipt_to_receivables(
                    s,
                    org_id=org_id,
                    receipt_id=rcpt["id"],
                    actor_user_id=admin_id,
                    allocations=[
                        {"receivable_id": rec["receivable_id"], "allocated_paise": 100000}
                    ],
                    period_id=period_id,
                )
                s.commit()
                return 200
            except AppError as exc:
                s.rollback()
                if exc.status_code == 409:
                    return 409
                raise

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(_alloc, [1, 2]))
    assert outcomes == [200, 409]

    # 2. AP/AR GL Reconciliation variance == 0
    gl_rec = client.get("/api/v1/reports/ar-gl-reconciliation").json()
    assert gl_rec["ar"]["reconciled"] is True and gl_rec["ap"]["reconciled"] is True

    # 3. Bank statement + recon confirm auth check + live Hindsight retain & recall
    ba = client.post(
        "/api/v1/banking/accounts",
        headers={"X-CSRF-Token": csrf},
        json={
            "account_code": "AXIS-0F",
            "bank_name": "Axis Bank",
            "account_number": "112233445566",
            "ifsc_code": "UTIB0000123",
        },
    ).json()
    csv_b = (
        b"txn_date,description,debit,credit,reference,utr\n"
        b"2026-04-09,NEFT Axis SMS Fee,25.00,0,AXF1,UTRF01\n"
    )
    st = client.post(
        "/api/v1/banking/statements/import",
        headers={"X-CSRF-Token": csrf},
        data={"bank_account_id": ba["id"]},
        files={"file": ("axis.csv", csv_b, "text/csv")},
    ).json()
    ln_id = client.get(f"/api/v1/banking/statements/{st['id']}").json()["lines"][0]["id"]
    m = client.post(
        "/api/v1/reconciliation/matches",
        headers={"X-CSRF-Token": csrf},
        json={
            "bank_account_id": ba["id"],
            "match_type": "bank_adjustment",
            "allocations": [
                {
                    "statement_line_id": ln_id,
                    "target_type": "bank_fee",
                    "target_id": "FEE",
                    "allocated_paise": 2500,
                }
            ],
        },
    ).json()

    client.cookies.set("ll_access_token", analyst_jwt)
    assert (
        client.post(
            f"/api/v1/reconciliation/matches/{m['id']}/confirm",
            headers={"X-CSRF-Token": csrf},
            json={"period_id": period_id},
        ).status_code
        == 403
    )

    client.cookies.set("ll_access_token", admin_jwt)
    conf = client.post(
        f"/api/v1/reconciliation/matches/{m['id']}/confirm",
        headers={"X-CSRF-Token": csrf},
        json={"period_id": period_id, "reason": "Verified Axis monthly SMS fee"},
    )
    assert conf.status_code == 200, conf.text
    adapter = HindsightAdapter(get_settings())
    if adapter.is_configured:
        import time

        assert conf.json()["hindsight_memory_id"] is not None
        precs = []
        for _ in range(8):
            with Session(engine) as s:
                set_tenant_context(s, org_id)
                _ = get_tenant_bank_id(s, org_id)
                precs = recall_reconciliation_precedents(
                    s, org_id=org_id, description="NEFT Axis SMS Fee", amount_paise=2500
                )
            if precs:
                break
            time.sleep(2.0)
        assert len(precs) >= 1
    assert date(2026, 4, 9).isoformat()
