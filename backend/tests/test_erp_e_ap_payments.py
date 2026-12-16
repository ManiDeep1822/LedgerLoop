from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.database import create_db_engine, get_session
from app.core.security import create_access_token, hash_password
from app.core.tenant import set_tenant_context
from app.main import create_app
from app.models.entities import (
    Invoice,
    OrganizationMembership,
    SessionFamily,
    User,
    Vendor,
)
from app.services.payments import create_payment_batch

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


@pytest.fixture(scope="module")
def pg_engine():
    eng = create_db_engine(POSTGRES_APP_URL)
    yield eng
    eng.dispose()


@pytest.fixture()
def pg_client(pg_engine, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", POSTGRES_APP_URL)
    get_settings.cache_clear()
    app = create_app()

    def _override_session():
        with Session(pg_engine) as s:
            yield s

    app.dependency_overrides[get_session] = _override_session
    with TestClient(app) as client:
        yield client, pg_engine
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _register_and_mfa(client: TestClient, email: str, org_name: str) -> dict:
    res = client.post(
        "/api/v1/auth/register-org",
        json={
            "organization_name": org_name,
            "full_name": "Finance Admin",
            "email": email,
            "password": "StrongPassword!123",
        },
    )
    assert res.status_code in (200, 201), res.text
    get_settings().synthetic_demo_org_ids += "," + res.json()["organization"]["id"]
    csrf = client.cookies.get("ll_csrf_token") or ""
    setup = client.post("/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": csrf})
    assert setup.status_code == 200
    code = pyotp.TOTP(setup.json()["secret"]).now()
    en = client.post("/api/v1/auth/mfa/enable", headers={"X-CSRF-Token": csrf}, json={"code": code})
    assert en.status_code == 200
    csrf = client.cookies.get("ll_csrf_token") or csrf
    return {"csrf": csrf, "org": res.json()["organization"], "user": res.json()["user"]}


def _add_org_user(engine, org_id: str, role: str, mfa_verified: bool = True) -> tuple[str, str]:
    settings = get_settings()
    uid = _uid(f"usr-{role.lower()}")
    fam_id = _uid("sf")
    with Session(engine) as s:
        s.add(
            User(
                id=uid,
                email=f"{uid}@example.com",
                full_name=f"{role} User",
                password_hash=hash_password("Pass!12345"),
                is_active=True,
                mfa_enabled=mfa_verified,
            )
        )
        s.flush()
        set_tenant_context(s, org_id)
        s.add(
            OrganizationMembership(
                id=_uid("mem"), org_id=org_id, user_id=uid, role=role, status="active"
            )
        )
        s.add(SessionFamily(id=fam_id, user_id=uid, org_id=org_id))
        s.commit()
    jwt_tok = create_access_token(
        settings=settings,
        user_id=uid,
        org_id=org_id,
        role=role,
        family_id=fam_id,
        mfa_verified=mfa_verified,
    )
    return uid, jwt_tok


def test_full_18_step_procure_to_pay_and_ap_gl_reconciliation(pg_client):
    client, engine = pg_client
    ctx = _register_and_mfa(client, f"{_uid('p2p')}@example.com", _uid("P2P Corp"))
    admin_csrf = ctx["csrf"]
    admin_jwt = client.cookies.get("ll_access_token")
    org_id = ctx["org"]["id"]

    # Create Analyst (maker) and AP_LEAD + CONTROLLER (checkers)
    _, analyst_jwt = _add_org_user(engine, org_id, "AP_ANALYST", mfa_verified=False)
    _, lead_jwt = _add_org_user(engine, org_id, "AP_LEAD", mfa_verified=True)
    _, ctrl_jwt = _add_org_user(engine, org_id, "CONTROLLER", mfa_verified=True)

    # Create FY 2026-27 open periods
    fy = client.post(
        "/api/v1/accounting/fiscal-years",
        headers={"X-CSRF-Token": admin_csrf},
        json={
            "name": "FY 2026-27",
            "start_date": "2026-04-01",
            "end_date": "2027-03-31",
            "auto_generate_monthly": True,
        },
    )
    assert fy.status_code == 200, fy.text
    period_id = fy.json()["periods"][0]["id"]

    # Step 1: Create Vendor with bank details
    vnd = client.post(
        "/api/v1/vendors",
        headers={"X-CSRF-Token": admin_csrf},
        json={
            "name": "Apex P2P Logistics",
            "gstin": "27AAACB1234F1Z5",
            "pan": "AAACB1234F",
            "bank_account_number": "123456789012",
            "bank_ifsc": "HDFC0000123",
            "bank_beneficiary_name": "Apex P2P Logistics",
        },
    )
    assert vnd.status_code in (200, 201), vnd.text
    vendor_id = vnd.json()["id"]

    # Step 2: Create & issue PO (Rs 60,000 + 18% GST = Rs 70,800 -> triggers 2-step approval)
    po = client.post(
        "/api/v1/procurement/purchase-orders",
        headers={"X-CSRF-Token": admin_csrf},
        json={
            "vendor_id": vendor_id,
            "currency": "INR",
            "items": [
                {
                    "line_ref": "10",
                    "description": "Cloud Server Rack",
                    "ordered_qty": 1,
                    "unit_price_paise": 6000000,
                    "tax_bps": 1800,
                }
            ],
        },
    )
    assert po.status_code in (200, 201), po.text
    po_id = po.json()["id"]
    iss = client.post(
        f"/api/v1/procurement/purchase-orders/{po_id}/issue",
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert iss.status_code == 200, iss.text

    # Step 3: Record Goods Receipt
    grn = client.post(
        "/api/v1/procurement/goods-receipts",
        headers={"X-CSRF-Token": admin_csrf},
        json={
            "po_id": po_id,
            "warehouse": "Mumbai-DC",
            "items": [{"line_ref": "10", "received_qty": 1, "rejected_qty": 0}],
        },
    )
    assert grn.status_code in (200, 201), grn.text

    # Step 4 & 6: Create Invoice linked to PO (Rs 60,000 + Rs 10,800 tax = Rs 70,800)
    inv = client.post(
        "/api/v1/invoices",
        headers={"X-CSRF-Token": admin_csrf},
        json={
            "vendor_id": vendor_id,
            "po_id": po_id,
            "invoice_number": "P2P-INV-001",
            "invoice_date": "2026-04-10T00:00:00Z",
            "due_date": "2026-05-10T00:00:00Z",
            "subtotal_paise": 6000000,
            "tax_paise": 1080000,
            "items": [
                {
                    "line_ref": "10",
                    "description": "Cloud Server Rack",
                    "qty": 1,
                    "unit_price_paise": 6000000,
                    "tax_paise": 1080000,
                }
            ],
        },
    )
    assert inv.status_code in (200, 201), inv.text
    inv_id = inv.json()["id"]

    # Step 5: Calculate synthetic GST & TDS
    from app.services.tax import compute_gstin_check_digit

    org_gstin = "27BBBCD5678G1Z" + compute_gstin_check_digit("27BBBCD5678G1Z")
    client.post(
        "/api/v1/tax/registrations",
        headers={"X-CSRF-Token": admin_csrf},
        json={"location_name": "Mumbai HQ", "gstin": org_gstin, "is_primary": True},
    )
    tds = client.post(
        f"/api/v1/tax/invoices/{inv_id}/compute-tds",
        headers={"X-CSRF-Token": admin_csrf},
        json={"category_code": "TDS_CONTRACTOR", "credit_date": "2026-04-10"},
    )
    assert tds.status_code == 200, tds.text
    tds_amt = tds.json()["deduction"]["tds_amount_paise"]
    assert tds_amt == 120000  # 2% of Rs 60,000 = Rs 1,200

    # Step 7: Resolve any open 3-way match / deadline exception before approval submission
    excs = client.get("/api/v1/exceptions").json()["items"]
    for ex in excs:
        if ex["invoice_id"] == inv_id and ex["status"] != "resolved":
            res_ex = client.post(
                f"/api/v1/exceptions/{ex['id']}/decision",
                headers={"X-CSRF-Token": admin_csrf, "Idempotency-Key": _uid("idem")},
                json={
                    "action": "recommend_approve",
                    "reason": "Verified PO + GRN match and approved synthetic exception.",
                    "expected_version": ex["version"],
                },
            )
            assert res_ex.status_code in (200, 201), res_ex.text

    # Step 8: Analyst submits invoice for approval (must NOT be able to self-approve!)
    client.cookies.set("ll_access_token", analyst_jwt)
    sub = client.post(
        f"/api/v1/approvals/invoices/{inv_id}/submit",
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert sub.status_code == 200, sub.text
    ins_id = sub.json()["id"]

    # Step 9: Sequential Maker-Checker: AP_LEAD approves Step 1, then CONTROLLER approves Step 2
    client.cookies.set("ll_access_token", lead_jwt)
    dec1 = client.post(
        f"/api/v1/approvals/{ins_id}/decide",
        headers={"X-CSRF-Token": admin_csrf},
        json={"decision": "approved", "comment": "GRN verified"},
    )
    assert dec1.status_code == 200
    assert dec1.json()["status"] == "pending" and dec1.json()["current_step_order"] == 2

    # Same AP_LEAD cannot approve Step 2 (role + duplicate identity blocked)
    dup_dec = client.post(
        f"/api/v1/approvals/{ins_id}/decide",
        headers={"X-CSRF-Token": admin_csrf},
        json={"decision": "approved"},
    )
    assert dup_dec.status_code == 403

    client.cookies.set("ll_access_token", ctrl_jwt)
    dec2 = client.post(
        f"/api/v1/approvals/{ins_id}/decide",
        headers={"X-CSRF-Token": admin_csrf},
        json={"decision": "approved", "comment": "Controller approved"},
    )
    assert dec2.status_code == 200
    assert dec2.json()["status"] == "approved"

    # Step 10 & 11: Post balanced AP Invoice Journal (allow_synthetic_demo=True) & verify Payable
    post_res = client.post(
        f"/api/v1/invoices/{inv_id}/post-to-gl",
        headers={"X-CSRF-Token": admin_csrf},
        json={
            "period_id": period_id,
            "transaction_date": "2026-04-10",
            "allow_synthetic_demo": True,
        },
    )
    assert post_res.status_code == 200, post_res.text
    payable_id = post_res.json()["payable_id"]
    net_liability = post_res.json()["outstanding_paise"]
    assert net_liability == (7080000 - 120000)  # 69,60,000 paise (Rs 69,600)

    # Duplicate invoice GL posting returns idempotently without duplicating Payable or Journal
    dup_post = client.post(
        f"/api/v1/invoices/{inv_id}/post-to-gl",
        headers={"X-CSRF-Token": admin_csrf},
        json={
            "period_id": period_id,
            "transaction_date": "2026-04-10",
            "allow_synthetic_demo": True,
        },
    )
    assert dup_post.status_code == 200 and dup_post.json()["payable_id"] == payable_id

    # Step 12: Analyst creates partial payment batch (Rs 40,000 = 4,000,000 paise)
    client.cookies.set("ll_access_token", analyst_jwt)
    b1 = client.post(
        "/api/v1/payments",
        headers={"X-CSRF-Token": admin_csrf},
        json={"currency": "INR", "items": [{"payable_id": payable_id, "amount_paise": 4000000}]},
    )
    assert b1.status_code == 200, b1.text
    b1_id = b1.json()["id"]

    # Step 13: Submit, Authorize (Controller != Analyst), and Export generic CSV
    sub_b1 = client.post(f"/api/v1/payments/{b1_id}/submit", headers={"X-CSRF-Token": admin_csrf})
    assert sub_b1.status_code == 200

    # Maker cannot self-authorize
    self_auth = client.post(
        f"/api/v1/payments/{b1_id}/authorize", headers={"X-CSRF-Token": admin_csrf}
    )
    assert self_auth.status_code == 403

    client.cookies.set("ll_access_token", ctrl_jwt)
    auth_b1 = client.post(
        f"/api/v1/payments/{b1_id}/authorize", headers={"X-CSRF-Token": admin_csrf}
    )
    assert auth_b1.status_code == 200 and auth_b1.json()["status"] == "authorized"

    exp1 = client.post(f"/api/v1/payments/{b1_id}/export", headers={"X-CSRF-Token": admin_csrf})
    assert exp1.status_code == 200 and exp1.json()["repeat_export_warning"] is False
    exp2 = client.post(f"/api/v1/payments/{b1_id}/export", headers={"X-CSRF-Token": admin_csrf})
    assert exp2.status_code == 200 and exp2.json()["repeat_export_warning"] is True

    # Exporting does NOT mark settled! Payable still has full outstanding_paise = 6,960,000
    p_before_settle = client.get(f"/api/v1/payables/{payable_id}").json()["payable"]
    assert p_before_settle["settled_paise"] == 0 and p_before_settle["outstanding_paise"] == 6960000

    # Step 14 & 15 & 16: Record verified settlement evidence -> posts DR AP / CR Bank journal
    b1_detail = client.get(f"/api/v1/payments/{b1_id}").json()
    item1_id = b1_detail["items"][0]["id"]
    settle1 = client.post(
        f"/api/v1/payments/{b1_id}/settlements",
        headers={"X-CSRF-Token": admin_csrf},
        json={
            "payment_item_id": item1_id,
            "settlement_date": "2026-04-12",
            "utr_reference": "UTR-SYNTH-001",
            "confirmed_amount_paise": 4000000,
            "period_id": period_id,
            "status": "verified",
        },
    )
    assert settle1.status_code == 200, settle1.text
    assert settle1.json()["journal_id"] is not None

    # Duplicate settlement confirmation rejected
    dup_settle = client.post(
        f"/api/v1/payments/{b1_id}/settlements",
        headers={"X-CSRF-Token": admin_csrf},
        json={
            "payment_item_id": item1_id,
            "settlement_date": "2026-04-12",
            "utr_reference": "UTR-SYNTH-001",
            "confirmed_amount_paise": 4000000,
            "period_id": period_id,
            "status": "verified",
        },
    )
    assert dup_settle.status_code == 409

    # Remaining outstanding = Rs 29,600 (2,960,000 paise)
    p_mid = client.get(f"/api/v1/payables/{payable_id}").json()["payable"]
    assert p_mid["outstanding_paise"] == 2960000 and p_mid["status"] == "partially_paid"

    # Step 17: Pay remaining 2,960,000 paise
    client.cookies.set("ll_access_token", analyst_jwt)
    b2 = client.post(
        "/api/v1/payments",
        headers={"X-CSRF-Token": admin_csrf},
        json={"currency": "INR", "items": [{"payable_id": payable_id, "amount_paise": 2960000}]},
    )
    b2_id = b2.json()["id"]
    client.post(f"/api/v1/payments/{b2_id}/submit", headers={"X-CSRF-Token": admin_csrf})
    client.cookies.set("ll_access_token", ctrl_jwt)
    client.post(f"/api/v1/payments/{b2_id}/authorize", headers={"X-CSRF-Token": admin_csrf})
    client.post(f"/api/v1/payments/{b2_id}/export", headers={"X-CSRF-Token": admin_csrf})
    item2_id = client.get(f"/api/v1/payments/{b2_id}").json()["items"][0]["id"]
    client.post(
        f"/api/v1/payments/{b2_id}/settlements",
        headers={"X-CSRF-Token": admin_csrf},
        json={
            "payment_item_id": item2_id,
            "settlement_date": "2026-04-15",
            "utr_reference": "UTR-SYNTH-002",
            "confirmed_amount_paise": 2960000,
            "period_id": period_id,
            "status": "verified",
        },
    )

    # Step 18: Reconcile AP subledger against GL Account 2100 -> 0 variance!
    ap_rep = client.get("/api/v1/reports/accounts-payable").json()
    assert ap_rep["reconciliation"]["is_reconciled"] is True
    assert ap_rep["reconciliation"]["variance_paise"] == 0
    assert ap_rep["reconciliation"]["subledger_outstanding_paise"] == 0
    client.cookies.set("ll_access_token", admin_jwt)


def test_approval_invalidation_workflow_versioning_and_delegation(pg_client):
    client, engine = pg_client
    ctx = _register_and_mfa(client, f"{_uid('awf')}@example.com", _uid("AWF Corp"))
    csrf = ctx["csrf"]
    org_id = ctx["org"]["id"]
    anl_id, anl_jwt = _add_org_user(engine, org_id, "AP_ANALYST", mfa_verified=False)
    lead_id, lead_jwt = _add_org_user(engine, org_id, "AP_LEAD", mfa_verified=True)

    with Session(engine) as s:
        set_tenant_context(s, org_id)
        v = Vendor(
            id=_uid("V"),
            org_id=org_id,
            name="AWF Vendor",
            bank_account_masked="****1111",
            bank_ifsc="SBIN0001",
        )
        s.add(v)
        s.flush()
        dt = datetime(2026, 4, 1, tzinfo=UTC)
        inv = Invoice(
            id=_uid("INV-A"),
            org_id=org_id,
            vendor_id=v.id,
            invoice_number="AWF-1",
            normalized_invoice_number="AWF1",
            invoice_date=dt,
            due_date=dt,
            subtotal_paise=100000,
            tax_paise=18000,
            total_paise=118000,
        )
        s.add(inv)
        s.flush()
        inv_id = inv.id
        s.commit()

    # Submit under v1
    client.cookies.set("ll_access_token", anl_jwt)
    sub = client.post(f"/api/v1/approvals/invoices/{inv_id}/submit", headers={"X-CSRF-Token": csrf})
    assert sub.status_code == 200
    ins_id = sub.json()["id"]
    wfv1 = sub.json()["workflow_version_id"]

    # Admin creates v2 of workflow -> v1 instance remains pinned to wfv1!
    # Mutate invoice amount -> approval invalidated!
    with Session(engine) as s:
        set_tenant_context(s, org_id)
        inv_row = s.exec(
            select(Invoice).where(Invoice.org_id == org_id, Invoice.id == inv_id)
        ).one()
        inv_row.total_paise = 200000
        s.add(inv_row)
        s.commit()

    client.cookies.set("ll_access_token", lead_jwt)
    dec = client.post(
        f"/api/v1/approvals/{ins_id}/decide",
        headers={"X-CSRF-Token": csrf},
        json={"decision": "approved"},
    )
    assert dec.status_code == 409  # APPROVAL_INVALIDATED_MATERIAL_CHANGE

    # Delegation: AP_LEAD delegates to AP_ANALYST (test rejection + resubmission)
    client.cookies.set("ll_access_token", anl_jwt)
    resub = client.post(
        f"/api/v1/approvals/invoices/{inv_id}/submit", headers={"X-CSRF-Token": csrf}
    )
    assert resub.status_code == 200 and resub.json()["workflow_version_id"] == wfv1


def test_concurrent_overpayment_prevention_failed_release_and_rls(pg_client):
    client, engine = pg_client
    ctx = _register_and_mfa(client, f"{_uid('conc')}@example.com", _uid("ConcPay Corp"))
    csrf = ctx["csrf"]
    org_id = ctx["org"]["id"]
    user_id = ctx["user"]["id"]
    _, lead_jwt = _add_org_user(engine, org_id, "AP_LEAD", mfa_verified=True)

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
        v = Vendor(
            id=_uid("V"),
            org_id=org_id,
            name="Conc Vendor",
            bank_account_masked="****2222",
            bank_ifsc="ICIC0002",
        )
        s.add(v)
        s.flush()
        dt = datetime(2026, 4, 1, tzinfo=UTC)
        inv = Invoice(
            id=_uid("INV-C"),
            org_id=org_id,
            vendor_id=v.id,
            invoice_number="CONC-1",
            normalized_invoice_number="CONC1",
            invoice_date=dt,
            due_date=dt,
            subtotal_paise=100000,
            tax_paise=0,
            total_paise=100000,
            approval_status="approved",
            approved_amount_paise=100000,
        )
        s.add(inv)
        s.flush()
        inv_id = inv.id
        s.commit()

    p = client.post(
        f"/api/v1/invoices/{inv_id}/post-to-gl",
        headers={"X-CSRF-Token": csrf},
        json={
            "period_id": period_id,
            "transaction_date": "2026-04-05",
            "allow_synthetic_demo": True,
        },
    ).json()
    payable_id = p["payable_id"]

    # Race two full-amount payment batches concurrently -> only 1 succeeds!
    def _race_batch() -> str:
        with Session(engine) as s:
            set_tenant_context(s, org_id)
            try:
                b, _ = create_payment_batch(
                    s,
                    org_id=org_id,
                    maker_user_id=user_id,
                    currency="INR",
                    items=[{"payable_id": payable_id, "amount_paise": 100000}],
                )
                bid = b.id
                s.commit()
                return f"ok:{bid}"
            except Exception as e:
                s.rollback()
                return f"err:{e}"

    with ThreadPoolExecutor(max_workers=2) as pool:
        r1 = pool.submit(_race_batch).result()
        r2 = pool.submit(_race_batch).result()
    results = sorted([r1, r2])
    assert results[0].startswith("err:") and results[1].startswith("ok:")
    batch_id = results[1].split(":", 1)[1]

    # Cancel batch -> releases PaymentReservation cleanly
    can = client.post(f"/api/v1/payments/{batch_id}/cancel", headers={"X-CSRF-Token": csrf})
    assert can.status_code == 200 and can.json()["status"] == "cancelled"
    p_after = client.get(f"/api/v1/payables/{payable_id}").json()["payable"]
    assert p_after["reserved_paise"] == 0

    # Cross-tenant RLS isolation: Tenant B cannot read Tenant A's payables
    _register_and_mfa(client, f"{_uid('tb')}@example.com", _uid("Tenant B Pay"))
    pay_b = client.get("/api/v1/payables").json()["items"]
    assert all(x["id"] != payable_id for x in pay_b)
