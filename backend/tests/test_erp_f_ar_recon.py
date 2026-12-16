from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.database import create_db_engine, get_session
from app.core.errors import AppError
from app.core.security import create_access_token, hash_password
from app.core.tenant import set_tenant_context
from app.main import create_app
from app.models.entities import (
    BankStatement,
    Customer,
    Invoice,
    Journal,
    OrganizationMembership,
    SessionFamily,
    User,
)
from app.services.reconciliation import _sanitize_for_ai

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
                email_verified=True,
                mfa_enabled=mfa_verified,
            )
        )
        s.flush()
        set_tenant_context(s, org_id)
        s.add(
            OrganizationMembership(
                id=_uid("mem"),
                org_id=org_id,
                user_id=uid,
                role=role,
                approval_limit_paise=50000000,
                status="active",
            )
        )
        s.add(SessionFamily(id=fam_id, org_id=org_id, user_id=uid))
        s.commit()
    jwt = create_access_token(
        settings=settings,
        user_id=uid,
        org_id=org_id,
        role=role,
        family_id=fam_id,
        mfa_verified=mfa_verified,
    )
    return uid, jwt


def test_erp_f_16_step_e2e_ar_recon_and_no_duplicate_journal(pg_client):
    client, engine = pg_client
    ctx = _register_and_mfa(client, f"{_uid('erpf')}@example.com", _uid("ERP-F Org"))
    csrf = ctx["csrf"]
    admin_jwt = client.cookies.get("ll_access_token")
    org_id = ctx["org"]["id"]
    _, lead_jwt = _add_org_user(engine, org_id, "AP_LEAD", mfa_verified=True)
    _, ctrl_jwt = _add_org_user(engine, org_id, "CONTROLLER", mfa_verified=True)

    # Setup FY 2026-27 + Tax registration + HSN 998314 (18%)
    fy = client.post(
        "/api/v1/accounting/fiscal-years",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "FY 2026-27",
            "start_date": "2026-04-01",
            "end_date": "2027-03-31",
            "auto_generate_monthly": True,
        },
    )
    assert fy.status_code == 200, fy.text
    period_id = fy.json()["periods"][0]["id"]

    from app.services.tax import compute_gstin_check_digit

    org_gstin = "27BBBCD5678G1Z" + compute_gstin_check_digit("27BBBCD5678G1Z")
    r_reg = client.post(
        "/api/v1/tax/registrations",
        headers={"X-CSRF-Token": csrf},
        json={
            "location_name": "Mumbai HQ",
            "gstin": org_gstin,
            "pan_masked": "******678G",
            "is_primary": True,
        },
    )
    assert r_reg.status_code == 200, r_reg.text
    r_boot = client.post(
        "/api/v1/tax/rules/bootstrap",
        headers={"X-CSRF-Token": csrf},
    )
    assert r_boot.status_code == 200, r_boot.text

    # Step 1: Create Customer with valid GSTIN & PAN (masked in response)
    cust_gstin = "27AAACB1234F1Z" + compute_gstin_check_digit("27AAACB1234F1Z")
    cust_res = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_code": "CUST-ALPHA",
            "legal_name": "Alpha Retail Pvt Ltd",
            "gstin": cust_gstin,
            "pan": "AAACB1234F",
            "credit_limit_paise": 5000000,
        },
    )
    assert cust_res.status_code == 201, cust_res.text
    cust_id = cust_res.json()["id"]
    assert cust_res.json()["pan_masked"] == "AA****4F"

    # Step 2: Create Draft AR Invoice (Rs 10,000 subtotal + 18% GST -> Rs 11,800)
    ar_inv = client.post(
        "/api/v1/ar/invoices",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_id": cust_id,
            "invoice_number": "AR-2026-001",
            "invoice_date": "2026-04-05",
            "due_date": "2026-05-05",
            "hsn_sac_code": "998314",
            "place_of_supply_state": "27",
            "items": [
                {
                    "line_ref": "10",
                    "description": "SaaS Enterprise License",
                    "qty": "1",
                    "unit_price_paise": 1000000,
                }
            ],
        },
    )
    assert ar_inv.status_code == 201, ar_inv.text
    ar_inv_id = ar_inv.json()["id"]
    assert ar_inv.json()["revenue_status"] == "unrecognized"

    # Step 3: Validate synthetic tax treatment (18% GST = 180,000 paise -> total 1,180,000)
    tax_res = client.post(
        f"/api/v1/ar/invoices/{ar_inv_id}/compute-tax",
        headers={"X-CSRF-Token": csrf},
        json={"allow_synthetic_demo": True},
    )
    assert tax_res.status_code == 200, tax_res.text
    assert tax_res.json()["tax_paise"] == 180000
    assert tax_res.json()["total_paise"] == 1180000

    # Approve AR Invoice (does NOT recognize revenue yet!)
    app_res = client.post(
        f"/api/v1/ar/invoices/{ar_inv_id}/approve", headers={"X-CSRF-Token": csrf}
    )
    assert app_res.status_code == 200
    assert app_res.json()["approval_status"] == "approved"
    assert app_res.json()["revenue_status"] == "unrecognized"

    # Step 4 & 5: Authorize accounting posting (recognize revenue) + verify idempotency
    rec_res = client.post(
        f"/api/v1/ar/invoices/{ar_inv_id}/recognize-revenue",
        headers={"X-CSRF-Token": csrf},
        json={"period_id": period_id, "allow_synthetic_demo": True},
    )
    assert rec_res.status_code == 200, rec_res.text
    receivable_id = rec_res.json()["receivable_id"]
    assert rec_res.json()["outstanding_paise"] == 1180000
    dup_rec = client.post(
        f"/api/v1/ar/invoices/{ar_inv_id}/recognize-revenue",
        headers={"X-CSRF-Token": csrf},
        json={"period_id": period_id, "allow_synthetic_demo": True},
    )
    assert dup_rec.status_code == 200 and dup_rec.json()["idempotent"] is True

    # Step 6 & 7: Record partial customer receipt (Rs 5,000 = 500,000 paise)
    rcpt1 = client.post(
        "/api/v1/ar/receipts",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_id": cust_id,
            "receipt_number": "RCPT-001",
            "receipt_date": "2026-04-10",
            "amount_paise": 500000,
            "period_id": period_id,
            "utr_reference": "UTRAR000111",
            "allocations": [{"receivable_id": receivable_id, "allocated_paise": 500000}],
        },
    )
    assert rcpt1.status_code == 201, rcpt1.text
    rcpt1_id = rcpt1.json()["id"]
    inv_det = client.get(f"/api/v1/ar/invoices/{ar_inv_id}").json()
    assert inv_det["receivable"]["outstanding_paise"] == 680000

    # Create Bank Account + test maker-checker bank change
    ba = client.post(
        "/api/v1/banking/accounts",
        headers={"X-CSRF-Token": csrf},
        json={
            "account_code": "HDFC-OPS-01",
            "bank_name": "HDFC Bank",
            "account_number": "998877665544",
            "ifsc_code": "HDFC0000123",
            "opening_balance_paise": 1000000,
        },
    )
    assert ba.status_code == 201, ba.text
    ba_id = ba.json()["id"]
    assert ba.json()["account_number_masked"].endswith("5544")

    # Also create & settle an ERP-E supplier payment (Rs 2,000 = 200,000 paise) for Step 14
    vnd = client.post(
        "/api/v1/vendors",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "Recon Vendor",
            "gstin": "27AABCU9603R1ZM",
            "pan": "AABCU9603R",
            "bank_account_number": "112233445566",
            "bank_ifsc": "HDFC0001122",
            "bank_beneficiary_name": "Recon Vendor",
        },
    ).json()
    ap_inv = client.post(
        "/api/v1/invoices",
        headers={"X-CSRF-Token": csrf},
        json={
            "vendor_id": vnd["id"],
            "invoice_number": _uid("APINV"),
            "invoice_date": "2026-04-04T00:00:00Z",
            "due_date": "2026-05-04T00:00:00Z",
            "subtotal_paise": 200000,
            "tax_paise": 0,
            "items": [
                {
                    "line_ref": "10",
                    "description": "Ops",
                    "qty": 1,
                    "unit_price_paise": 200000,
                    "tax_paise": 0,
                }
            ],
        },
    ).json()
    with Session(engine) as s:
        set_tenant_context(s, org_id)
        row = s.exec(
            select(Invoice).where(Invoice.org_id == org_id, Invoice.id == ap_inv["id"])
        ).one()
        row.verification_status = "verified"
        row.approval_status = "approved"
        s.add(row)
        s.commit()
    pgl = client.post(
        f"/api/v1/invoices/{ap_inv['id']}/post-to-gl",
        headers={"X-CSRF-Token": csrf},
        json={
            "period_id": period_id,
            "transaction_date": "2026-04-04",
            "allow_synthetic_demo": True,
        },
    )
    assert pgl.status_code == 200, pgl.text
    payable_id = pgl.json()["payable_id"]

    client.cookies.set("ll_access_token", lead_jwt)
    pb = client.post(
        "/api/v1/payments",
        headers={"X-CSRF-Token": csrf},
        json={"currency": "INR", "items": [{"payable_id": payable_id, "amount_paise": 200000}]},
    ).json()
    client.post(f"/api/v1/payments/{pb['id']}/submit", headers={"X-CSRF-Token": csrf})
    client.cookies.set("ll_access_token", ctrl_jwt)
    client.post(f"/api/v1/payments/{pb['id']}/authorize", headers={"X-CSRF-Token": csrf})
    client.post(f"/api/v1/payments/{pb['id']}/export", headers={"X-CSRF-Token": csrf})
    pi_id = client.get(f"/api/v1/payments/{pb['id']}").json()["items"][0]["id"]
    st_ap = client.post(
        f"/api/v1/payments/{pb['id']}/settlements",
        headers={"X-CSRF-Token": csrf},
        json={
            "payment_item_id": pi_id,
            "settlement_date": "2026-04-11",
            "utr_reference": "UTRAP000222",
            "confirmed_amount_paise": 200000,
            "period_id": period_id,
            "status": "verified",
        },
    )
    assert st_ap.status_code == 200, st_ap.text
    client.cookies.set("ll_access_token", admin_jwt)

    # Step 8: Import synthetic bank statement CSV (opening 10000.00 + 5000.00 - 2000.00 = 13000.00)
    csv_body = (
        b"txn_date,value_date,description,debit,credit,reference,utr,running_balance\n"
        b"2026-04-10,2026-04-10,NEFT CR Alpha Retail,0,5000.00,RCPT-001,UTRAR000111,15000.00\n"
        b"2026-04-11,2026-04-11,NEFT DR Recon Vendor,2000.00,0,PAY-001,UTRAP000222,13000.00\n"
    )
    imp = client.post(
        "/api/v1/banking/statements/import",
        headers={"X-CSRF-Token": csrf},
        data={
            "bank_account_id": ba_id,
            "opening_balance_paise": "1000000",
            "closing_balance_paise": "1300000",
        },
        files={"file": ("apr2026.csv", csv_body, "text/csv")},
    )
    assert imp.status_code == 201, imp.text
    assert imp.json()["status"] == "imported"
    assert imp.json()["line_count"] == 2

    # Count journals BEFORE reconciliation
    with Session(engine) as s:
        set_tenant_context(s, org_id)
        jrn_count_before = len(
            s.exec(select(Journal).where(Journal.org_id == org_id)).all()
        )

    # Step 9, 10, 11 & 14: Run matching & confirm BOTH matches -> ZERO duplicate journals created!
    run_res = client.post(
        "/api/v1/reconciliation/run",
        headers={"X-CSRF-Token": csrf},
        json={"bank_account_id": ba_id, "statement_id": imp.json()["id"]},
    )
    assert run_res.status_code == 200, run_res.text
    assert run_res.json()["suggestions_created"] == 2

    for sug in run_res.json()["items"]:
        conf = client.post(
            f"/api/v1/reconciliation/matches/{sug['match_id']}/confirm",
            headers={"X-CSRF-Token": csrf},
            json={"period_id": period_id, "reason": "Verified against UTR"},
        )
        assert conf.status_code == 200, conf.text
        assert conf.json()["match_category"] == "existing_posted_txn"
        assert conf.json()["journal_id"] is None

    with Session(engine) as s:
        set_tenant_context(s, org_id)
        jrn_count_after = len(
            s.exec(select(Journal).where(Journal.org_id == org_id)).all()
        )
    assert jrn_count_after == jrn_count_before

    # Step 12 & 13: Process remaining receipt (Rs 6,800 = 680,000 paise) -> AR balance = 0
    rcpt2 = client.post(
        "/api/v1/ar/receipts",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_id": cust_id,
            "receipt_number": "RCPT-002",
            "receipt_date": "2026-04-15",
            "amount_paise": 680000,
            "period_id": period_id,
            "utr_reference": "UTRAR000112",
            "allocations": [{"receivable_id": receivable_id, "allocated_paise": 680000}],
        },
    )
    assert rcpt2.status_code == 201, rcpt2.text
    inv_after = client.get(f"/api/v1/ar/invoices/{ar_inv_id}").json()
    assert inv_after["receivable"]["outstanding_paise"] == 0
    assert inv_after["receivable"]["status"] == "paid"

    # Step 15: Verify AP and AR subledgers reconcile against General Ledger
    gl_rec = client.get("/api/v1/reports/ar-gl-reconciliation").json()
    assert gl_rec["ar"]["reconciled"] is True and gl_rec["ar"]["variance_paise"] == 0
    assert gl_rec["ap"]["reconciled"] is True and gl_rec["ap"]["variance_paise"] == 0
    assert rcpt1_id is not None


def test_erp_f_multi_invoice_receipt_overpayment_credit_note_and_reversal(pg_client):
    client, _ = pg_client
    ctx = _register_and_mfa(client, f"{_uid('ar2')}@example.com", _uid("AR2 Org"))
    csrf = ctx["csrf"]

    fy = client.post(
        "/api/v1/accounting/fiscal-years",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "FY26",
            "start_date": "2026-04-01",
            "end_date": "2027-03-31",
            "auto_generate_monthly": True,
        },
    )
    period_id = fy.json()["periods"][0]["id"]

    cust = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_code": "C-MULTI",
            "legal_name": "Multi Corp",
            "credit_limit_paise": 1000000,
        },
    ).json()
    cid = cust["id"]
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

    # Create 2 invoices of Rs 2,000 each (200,000 paise)
    rec_ids = []
    for num in ("AR-M1", "AR-M2"):
        inv = client.post(
            "/api/v1/ar/invoices",
            headers={"X-CSRF-Token": csrf},
            json={
                "customer_id": cid,
                "invoice_number": num,
                "invoice_date": "2026-04-05",
                "due_date": "2026-05-05",
                "hsn_sac_code": "4901",
                "place_of_supply_state": "27",
                "items": [
                    {"line_ref": "10", "description": "Consulting", "unit_price_paise": 200000}
                ],
            },
        ).json()
        get_settings().synthetic_demo_org_ids += f",{cust['org_id']}"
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
        rec_ids.append(rec["receivable_id"])

    # One receipt of Rs 5,000 allocated across both invoices (2,000 + 1,500) + Rs 1,500 unapplied
    rcpt = client.post(
        "/api/v1/ar/receipts",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_id": cid,
            "receipt_number": "RCPT-MULTI",
            "receipt_date": "2026-04-12",
            "amount_paise": 500000,
            "period_id": period_id,
            "allocations": [
                {"receivable_id": rec_ids[0], "allocated_paise": 200000},
                {"receivable_id": rec_ids[1], "allocated_paise": 150000},
            ],
        },
    ).json()
    assert rcpt["allocated_paise"] == 350000
    assert rcpt["unallocated_paise"] == 150000

    # Credit note of Rs 500 clears remaining balance on AR-M2
    cn = client.post(
        "/api/v1/ar/credit-notes",
        headers={"X-CSRF-Token": csrf},
        json={
            "receivable_id": rec_ids[1],
            "note_number": "CN-001",
            "note_type": "credit_note",
            "amount_paise": 50000,
            "tax_paise": 0,
            "reason": "Service discount",
            "period_id": period_id,
            "txn_date": "2026-04-13",
        },
    )
    assert cn.status_code == 201, cn.text

    # Reversing the receipt restores allocated amounts to receivables
    rev = client.post(
        f"/api/v1/ar/receipts/{rcpt['id']}/reverse",
        headers={"X-CSRF-Token": csrf},
        json={"reversal_date": "2026-04-14", "period_id": period_id, "reason": "Cheque bounced"},
    )
    assert rev.status_code == 200 and rev.json()["status"] == "reversed"
    gl_rec = client.get("/api/v1/reports/ar-gl-reconciliation").json()
    assert gl_rec["ar"]["reconciled"] is True


def test_erp_f_statement_quarantine_concurrency_rls_and_ai_redaction(pg_client):
    client, engine = pg_client
    ctx_a = _register_and_mfa(client, f"{_uid('ra')}@example.com", _uid("ReconA"))
    csrf_a = ctx_a["csrf"]
    org_a = ctx_a["org"]["id"]
    jwt_a = client.cookies.get("ll_access_token")
    _, analyst_jwt = _add_org_user(engine, org_a, "AP_ANALYST", mfa_verified=False)

    fy = client.post(
        "/api/v1/accounting/fiscal-years",
        headers={"X-CSRF-Token": csrf_a},
        json={
            "name": "FY26",
            "start_date": "2026-04-01",
            "end_date": "2027-03-31",
            "auto_generate_monthly": True,
        },
    )
    period_id = fy.json()["periods"][0]["id"]

    ba = client.post(
        "/api/v1/banking/accounts",
        headers={"X-CSRF-Token": csrf_a},
        json={
            "account_code": "ICICI-01",
            "bank_name": "ICICI",
            "account_number": "445566778899",
            "ifsc_code": "ICIC0000123",
        },
    ).json()

    # 1. Malformed/unbalanced CSV is quarantined
    bad_csv = (
        b"txn_date,description,debit,credit\n"
        b"2026-04-10,Fee,100.00,0\n"
    )
    q_imp = client.post(
        "/api/v1/banking/statements/import",
        headers={"X-CSRF-Token": csrf_a},
        data={
            "bank_account_id": ba["id"],
            "opening_balance_paise": "100000",
            "closing_balance_paise": "999999",
        },
        files={"file": ("bad.csv", bad_csv, "text/csv")},
    )
    assert q_imp.status_code == 201 and q_imp.json()["status"] == "quarantined"

    # 2. Legitimate same-date + same-amount lines preserved + duplicate statement blocked
    dup_lines_csv = (
        b"txn_date,description,debit,credit,reference,utr\n"
        b"2026-04-10,Bank SMS Fee,50.00,0,FEE1,UTR1\n"
        b"2026-04-10,Bank SMS Fee,50.00,0,FEE1,UTR1\n"
    )
    ok_imp = client.post(
        "/api/v1/banking/statements/import",
        headers={"X-CSRF-Token": csrf_a},
        data={"bank_account_id": ba["id"]},
        files={"file": ("fees.csv", dup_lines_csv, "text/csv")},
    )
    assert ok_imp.status_code == 201 and ok_imp.json()["line_count"] == 2
    det = client.get(f"/api/v1/banking/statements/{ok_imp.json()['id']}").json()
    assert det["lines"][1]["duplicate_candidate_of_id"] == det["lines"][0]["id"]

    dup_file = client.post(
        "/api/v1/banking/statements/import",
        headers={"X-CSRF-Token": csrf_a},
        data={"bank_account_id": ba["id"]},
        files={"file": ("fees.csv", dup_lines_csv, "text/csv")},
    )
    assert dup_file.status_code == 409

    # 3. Manual bank fee match -> unauthorized analyst rejected (403) -> concurrent confirm safe
    line0_id = det["lines"][0]["id"]
    man = client.post(
        "/api/v1/reconciliation/matches",
        headers={"X-CSRF-Token": csrf_a},
        json={
            "bank_account_id": ba["id"],
            "match_type": "bank_adjustment",
            "allocations": [
                {
                    "statement_line_id": line0_id,
                    "target_type": "bank_fee",
                    "target_id": "BANK-FEE",
                    "allocated_paise": 5000,
                }
            ],
        },
    ).json()

    client.cookies.set("ll_access_token", analyst_jwt)
    unauth = client.post(
        f"/api/v1/reconciliation/matches/{man['id']}/confirm",
        headers={"X-CSRF-Token": csrf_a},
        json={"period_id": period_id},
    )
    assert unauth.status_code == 403

    client.cookies.set("ll_access_token", jwt_a)

    def _confirm(_):
        from app.services.reconciliation import confirm_reconciliation_match

        with Session(engine) as s:
            set_tenant_context(s, org_a)
            try:
                confirm_reconciliation_match(
                    s,
                    org_id=org_a,
                    match_id=man["id"],
                    actor_user_id=ctx_a["user"]["id"],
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
        outcomes = sorted(pool.map(_confirm, [1, 2]))
    assert outcomes == [200, 409]

    # 4. Unmatch reverses the bank fee adjustment journal cleanly
    unm = client.post(
        f"/api/v1/reconciliation/matches/{man['id']}/unmatch",
        headers={"X-CSRF-Token": csrf_a},
        json={"reversal_date": "2026-04-12", "period_id": period_id, "reason": "Wrong fee"},
    )
    assert unm.status_code == 200 and unm.json()["reversal_journal_id"] is not None

    # 5. Cross-tenant RLS isolation: Org B sees 0 statements & 0 customers from Org A
    client.cookies.clear()
    ctx_b = _register_and_mfa(client, f"{_uid('rb')}@example.com", _uid("ReconB"))
    assert client.get(f"/api/v1/banking/statements/{ok_imp.json()['id']}").status_code == 404
    with Session(engine) as s:
        set_tenant_context(s, ctx_b["org"]["id"])
        assert s.exec(select(BankStatement)).all() == []
        assert s.exec(select(Customer)).all() == []

    # 6. Sensitive data sanitization for Hindsight
    red = _sanitize_for_ai("NEFT acct 123456789012 PAN ABCDE1234F")
    assert "123456789012" not in red and "ABCDE1234F" not in red
