from __future__ import annotations

import os
import uuid

from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.database import create_db_engine, get_session
from app.core.tenant import set_tenant_context
from app.integrations.groq_client import GroqAdapter
from app.integrations.hindsight import HindsightAdapter
from app.main import create_app
from app.models.entities import Account, ExceptionCase, Invoice, Policy, Vendor
from app.services.benchmark import run_fair_evaluation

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


def test_erp_g_step0_reversed_journals_assistant_and_live_benchmark(pg_client):
    client, engine = pg_client
    res = client.post(
        "/api/v1/auth/register-org",
        json={
            "organization_name": _uid("Step0G Org"),
            "full_name": "Step0G Admin",
            "email": f"{_uid('step0g')}@example.com",
            "password": "StrongPassword!123",
        },
    )
    assert res.status_code in (200, 201), res.text
    org_id = res.json()["organization"]["id"]
    csrf = client.cookies.get("ll_csrf_token") or ""
    setup = client.post("/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": csrf})
    code = pyotp.TOTP(setup.json()["secret"]).now()
    en = client.post("/api/v1/auth/mfa/enable", headers={"X-CSRF-Token": csrf}, json={"code": code})
    assert en.status_code == 200
    csrf = client.cookies.get("ll_csrf_token") or csrf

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

    with Session(engine) as s:
        set_tenant_context(s, org_id)
        accts = {a.code: a for a in s.exec(select(Account).where(Account.org_id == org_id)).all()}
        cash_id = accts["1100"].id
        opex_id = accts["5200"].id

    # Post and then reverse an expense journal -> BS & CF must net cleanly to 0
    j = client.post(
        "/api/v1/accounting/journals",
        headers={"X-CSRF-Token": csrf},
        json={
            "transaction_date": "2026-04-05",
            "period_id": period_id,
            "description": "Temp expense",
            "lines": [
                {"account_id": opex_id, "debit_paise": 50000, "credit_paise": 0},
                {"account_id": cash_id, "debit_paise": 0, "credit_paise": 50000},
            ],
        },
    ).json()
    client.post(f"/api/v1/accounting/journals/{j['id']}/post", headers={"X-CSRF-Token": csrf})
    rev = client.post(
        f"/api/v1/accounting/journals/{j['id']}/reverse",
        headers={"X-CSRF-Token": csrf},
        json={"reversal_date": "2026-04-06", "period_id": period_id, "description": "Reverse"},
    )
    assert rev.status_code == 200

    bs = client.get("/api/v1/reports/balance-sheet?as_of=2026-04-30").json()["primary"]
    assert bs["equation_balanced"] is True and bs["total_assets_paise"] == 0
    cf = client.get("/api/v1/reports/cash-flow?from_date=2026-04-01&to_date=2026-04-30").json()
    assert cf["reconciles_with_gl"] is True and cf["closing_cash_paise"] == 0

    # Fair Memory ON vs OFF benchmark (live when Hindsight & Groq configured)
    settings = get_settings()
    hs = HindsightAdapter(settings)
    gq = GroqAdapter(settings)
    if hs.is_configured and gq.is_configured:
        with Session(engine) as s:
            set_tenant_context(s, org_id)
            if not s.exec(select(Policy).where(Policy.org_id == org_id, Policy.is_current)).first():
                s.add(
                    Policy(
                        id=f"POL-{uuid.uuid4().hex[:6].upper()}",
                        org_id=org_id,
                        version="POL-2026-STEP0G",
                        description="Default Step 0G policy",
                        is_current=True,
                        rules_json={"rate_variance_pct": 5.0},
                    )
                )
            v_id = f"VND-{uuid.uuid4().hex[:6].upper()}"
            s.add(
                Vendor(
                    id=v_id,
                    org_id=org_id,
                    name="Step0G Freight Ltd",
                    legal_name="Step0G Freight Ltd",
                    vendor_code=f"V-{uuid.uuid4().hex[:5].upper()}",
                    category="logistics",
                    active=True,
                    registration_status="registered",
                    payment_terms="Net 30",
                    currency="INR",
                )
            )
            s.flush()
            types = [
                "rate_variance",
                "missing_grn",
                "possible_duplicate",
                "extra_charge",
                "rate_variance",
                "missing_grn",
            ]
            now = datetime.now(UTC)
            for idx, ptype in enumerate(types, start=1):
                inv_id = f"INV-S0G-{idx}-{uuid.uuid4().hex[:4].upper()}"
                s.add(
                    Invoice(
                        id=inv_id,
                        org_id=org_id,
                        vendor_id=v_id,
                        invoice_number=inv_id,
                        normalized_invoice_number=inv_id.lower(),
                        invoice_date=now - timedelta(days=5),
                        due_date=now + timedelta(days=25),
                        currency="INR",
                        subtotal_paise=100000 + idx * 1000,
                        tax_paise=18000,
                        total_paise=118000 + idx * 1000,
                    )
                )
                s.flush()
                s.add(
                    ExceptionCase(
                        id=f"EXC-S0G-{idx}-{uuid.uuid4().hex[:4].upper()}",
                        org_id=org_id,
                        invoice_id=inv_id,
                        vendor_id=v_id,
                        primary_type=ptype,
                        findings_json=[
                            {
                                "type": ptype,
                                "severity": "medium",
                                "message": f"Synthetic held-out Step 0G {ptype} case #{idx}",
                                "variance_pct": 2.1 if ptype == "rate_variance" else 0.0,
                            }
                        ],
                        severity="medium",
                        status="open",
                    )
                )
            s.commit()
            set_tenant_context(s, org_id)
            run = run_fair_evaluation(
                session=s,
                settings=settings,
                hindsight=hs,
                groq=gq,
                org_id=org_id,
                seed=42,
                max_cases=6,
            )
            assert run.status == "completed"
            assert run.metrics_json is not None
            assert run.metrics_json.get("unsafe_count", 0) == 0
            print("STEP0_G_EVAL_METRICS:", run.id, run.metrics_json)
        hs.close()
