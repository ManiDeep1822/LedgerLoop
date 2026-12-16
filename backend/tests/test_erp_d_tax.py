from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.database import create_db_engine, get_session
from app.core.security import create_access_token, hash_password
from app.core.tenant import set_tenant_context
from app.main import create_app
from app.models.entities import (
    InputTaxCredit,
    Invoice,
    InvoiceItem,
    OrganizationMembership,
    SessionFamily,
    User,
    Vendor,
)
from app.services.tax import (
    calculate_invoice_tds,
    compute_gstin_check_digit,
    prepare_tax_accounting_mapping,
    validate_gstin,
    validate_pan,
)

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


def _make_gstin(state: str, pan: str = "ABCDE1234F") -> str:
    base14 = f"{state}{pan}1Z"
    return base14 + compute_gstin_check_digit(base14)


def _register_and_mfa(client: TestClient, email: str, org_name: str) -> dict:
    res = client.post(
        "/api/v1/auth/register-org",
        json={
            "organization_name": org_name,
            "full_name": "Tax Controller",
            "email": email,
            "password": "StrongPassword!123",
        },
    )
    assert res.status_code in (200, 201), res.text
    csrf = client.cookies.get("ll_csrf_token") or ""
    setup = client.post("/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": csrf})
    assert setup.status_code == 200, setup.text
    code = pyotp.TOTP(setup.json()["secret"]).now()
    enable = client.post(
        "/api/v1/auth/mfa/enable", headers={"X-CSRF-Token": csrf}, json={"code": code}
    )
    assert enable.status_code == 200, enable.text
    csrf = client.cookies.get("ll_csrf_token") or csrf
    return {"csrf": csrf, "org": res.json()["organization"], "user": res.json()["user"]}


def test_gstin_and_pan_validation():
    assert validate_pan("ABCDE1234F") is True
    assert validate_pan("BADPAN123") is False
    valid_mh = _make_gstin("27", "AABCU9603R")
    ok, st = validate_gstin(valid_mh)
    assert ok is True and st == "27"
    bad_chk = valid_mh[:-1] + ("0" if valid_mh[-1] != "0" else "1")
    assert validate_gstin(bad_chk)[0] is False
    assert validate_gstin(_make_gstin("90"))[0] is False


def test_gst_engine_intra_inter_utgst_rcm_inclusive_itc_and_gstr2b(pg_client):
    client, engine = pg_client
    ctx = _register_and_mfa(client, f"{_uid('gst')}@example.com", _uid("GST Corp"))
    csrf = ctx["csrf"]
    org_id = ctx["org"]["id"]

    # Register Org GSTIN in Maharashtra (27)
    org_gstin = _make_gstin("27", "AAACB1234F")
    r_reg = client.post(
        "/api/v1/tax/registrations",
        headers={"X-CSRF-Token": csrf},
        json={
            "location_name": "Mumbai HQ",
            "gstin": org_gstin,
            "pan_masked": "******234F",
            "is_primary": True,
        },
    )
    assert r_reg.status_code == 200, r_reg.text

    # Seed Vendors (MH Intra-state, KA Inter-state, Chandigarh UT 04, Missing GSTIN) + Invoices
    v_mh_gstin = _make_gstin("27", "BBBCD5678G")
    v_ka_gstin = _make_gstin("29", "CCCDE9012H")
    v_ch_gstin = _make_gstin("04", "DDDFF3456J")

    with Session(engine) as s:
        set_tenant_context(s, org_id)
        v_mh = Vendor(
            id=_uid("V-MH"),
            org_id=org_id,
            name="MH Vendor",
            gstin=v_mh_gstin,
            pan_masked="******678G",
        )
        v_ka = Vendor(
            id=_uid("V-KA"),
            org_id=org_id,
            name="KA Vendor",
            gstin=v_ka_gstin,
            pan_masked="******012H",
        )
        v_ch = Vendor(
            id=_uid("V-CH"),
            org_id=org_id,
            name="CH Vendor",
            gstin=v_ch_gstin,
            pan_masked="******456J",
        )
        v_nogst = Vendor(id=_uid("V-NG"), org_id=org_id, name="Unreg Vendor", gstin="")
        s.add_all([v_mh, v_ka, v_ch, v_nogst])
        s.flush()

        dt = datetime(2026, 5, 10, tzinfo=UTC)
        inv_intra = Invoice(
            id=_uid("INV-INTRA"),
            org_id=org_id,
            vendor_id=v_mh.id,
            invoice_number="MH-001",
            normalized_invoice_number="MH001",
            invoice_date=dt,
            due_date=dt,
            subtotal_paise=100000,
            tax_paise=18000,
            total_paise=118000,
        )
        inv_inter = Invoice(
            id=_uid("INV-INTER"),
            org_id=org_id,
            vendor_id=v_ka.id,
            invoice_number="KA-001",
            normalized_invoice_number="KA001",
            invoice_date=dt,
            due_date=dt,
            subtotal_paise=100000,
            tax_paise=18000,
            total_paise=118000,
        )
        inv_ut = Invoice(
            id=_uid("INV-UT"),
            org_id=org_id,
            vendor_id=v_ch.id,
            invoice_number="CH-001",
            normalized_invoice_number="CH001",
            invoice_date=dt,
            due_date=dt,
            subtotal_paise=100000,
            tax_paise=18000,
            total_paise=118000,
        )
        inv_rcm = Invoice(
            id=_uid("INV-RCM"),
            org_id=org_id,
            vendor_id=v_mh.id,
            invoice_number="GTA-001",
            normalized_invoice_number="GTA001",
            invoice_date=dt,
            due_date=dt,
            subtotal_paise=100000,
            tax_paise=0,
            total_paise=100000,
        )
        inv_blk = Invoice(
            id=_uid("INV-BLK"),
            org_id=org_id,
            vendor_id=v_mh.id,
            invoice_number="CAT-001",
            normalized_invoice_number="CAT001",
            invoice_date=dt,
            due_date=dt,
            subtotal_paise=50000,
            tax_paise=2500,
            total_paise=52500,
        )
        inv_inc = Invoice(
            id=_uid("INV-INC"),
            org_id=org_id,
            vendor_id=v_mh.id,
            invoice_number="INC-001",
            normalized_invoice_number="INC001",
            invoice_date=dt,
            due_date=dt,
            subtotal_paise=118000,
            tax_paise=18000,
            total_paise=118000,
        )
        inv_unsup = Invoice(
            id=_uid("INV-UNS"),
            org_id=org_id,
            vendor_id=v_nogst.id,
            invoice_number="UNS-001",
            normalized_invoice_number="UNS001",
            invoice_date=dt,
            due_date=dt,
            subtotal_paise=10000,
            tax_paise=1800,
            total_paise=11800,
        )
        s.add_all([inv_intra, inv_inter, inv_ut, inv_rcm, inv_blk, inv_inc, inv_unsup])
        s.flush()
        s.add(
            InvoiceItem(
                id=_uid("II"),
                org_id=org_id,
                invoice_id=inv_intra.id,
                line_ref="1",
                description="IT",
                qty=1,
                unit_price_paise=110000,
            )
        )
        s.flush()
        ids = {
            "intra": inv_intra.id,
            "inter": inv_inter.id,
            "ut": inv_ut.id,
            "rcm": inv_rcm.id,
            "blk": inv_blk.id,
            "inc": inv_inc.id,
            "unsup": inv_unsup.id,
        }
        s.commit()

    # 1. Intra-state with line discount (110,000 - 10,000 = 100,000 -> 9,000 CGST + 9,000 SGST)
    c1 = client.post(
        f"/api/v1/tax/invoices/{ids['intra']}/compute-gst",
        headers={"X-CSRF-Token": csrf},
        json={"hsn_sac_code": "998314", "line_discounts_paise": {"1": 10000}},
    )
    assert c1.status_code == 200, c1.text
    assert c1.json()["supply_type"] == "intra_state"
    assert c1.json()["cgst_paise"] == 9000 and c1.json()["sgst_paise"] == 9000

    # 2. Inter-state (IGST 18,000)
    c2 = client.post(
        f"/api/v1/tax/invoices/{ids['inter']}/compute-gst",
        headers={"X-CSRF-Token": csrf},
        json={"hsn_sac_code": "8471"},
    )
    assert c2.status_code == 200
    assert c2.json()["supply_type"] == "inter_state" and c2.json()["igst_paise"] == 18000

    # 3. Union Territory (04 Chandigarh -> CGST 9,000 + UTGST 9,000)
    c3 = client.post(
        f"/api/v1/tax/invoices/{ids['ut']}/compute-gst",
        headers={"X-CSRF-Token": csrf},
        json={"hsn_sac_code": "8471", "place_of_supply_state": "04"},
    )
    assert c3.status_code == 200
    assert c3.json()["supply_type"] == "union_territory" and c3.json()["utgst_paise"] == 9000

    # 4. RCM (SAC 996511 GTA 5% -> 2,500 CGST + 2,500 SGST, is_reverse_charge=True)
    c4 = client.post(
        f"/api/v1/tax/invoices/{ids['rcm']}/compute-gst",
        headers={"X-CSRF-Token": csrf},
        json={"hsn_sac_code": "996511"},
    )
    assert c4.status_code == 200
    assert c4.json()["is_reverse_charge"] is True and c4.json()["tax_amount_paise"] == 5000

    # 5. Blocked ITC u/s 17(5) (SAC 996331 catering) + GSTR-2B import does NOT make it eligible
    c5 = client.post(
        f"/api/v1/tax/invoices/{ids['blk']}/compute-gst",
        headers={"X-CSRF-Token": csrf},
        json={"hsn_sac_code": "996331"},
    )
    assert c5.status_code == 200

    csv_2b = (
        "supplier_gstin,invoice_number,taxable_value_paise,igst_paise,cgst_paise,sgst_paise,cess_paise\n"
        f"{v_mh_gstin},MH-001,100000,0,9000,9000,0\n"
        f"{v_mh_gstin},CAT-001,50000,0,1250,1250,0\n"
    )
    imp = client.post(
        "/api/v1/tax/reconciliation/gstr2b-import",
        headers={"X-CSRF-Token": csrf},
        json={"csv_text": csv_2b},
    )
    assert imp.status_code == 200 and imp.json()["imported_count"] == 2

    itc_list = client.get("/api/v1/tax/itc").json()["items"]
    cat_itc = next(i for i in itc_list if i["invoice_number"] == "CAT-001")
    assert cat_itc["eligibility_status"] == "blocked_17_5"
    assert cat_itc["gstr2b_status"] == "matched"

    # 6. Tax-inclusive pricing (118,000 total @ 18% -> 100,000 base + 18,000 tax)
    c6 = client.post(
        f"/api/v1/tax/invoices/{ids['inc']}/compute-gst",
        headers={"X-CSRF-Token": csrf},
        json={"hsn_sac_code": "8471", "pricing_mode": "inclusive"},
    )
    assert c6.status_code == 200
    assert c6.json()["taxable_base_paise"] == 100000 and c6.json()["tax_amount_paise"] == 18000

    # 7. Unsupported missing GSTIN -> status="unsupported"
    c7 = client.post(
        f"/api/v1/tax/invoices/{ids['unsup']}/compute-gst",
        headers={"X-CSRF-Token": csrf},
        json={"hsn_sac_code": "8471"},
    )
    assert c7.status_code == 200
    assert c7.json()["status"] == "unsupported"

    # 8. Accounting mapping preview is balanced
    with Session(engine) as s:
        set_tenant_context(s, org_id)
        from app.models.entities import TaxCalculation

        calc_obj = s.exec(
            select(TaxCalculation).where(
                TaxCalculation.org_id == org_id, TaxCalculation.id == c1.json()["id"]
            )
        ).one()
        itc_obj = s.exec(
            select(InputTaxCredit).where(
                InputTaxCredit.org_id == org_id, InputTaxCredit.invoice_id == ids["intra"]
            )
        ).one()
        acct_lines = prepare_tax_accounting_mapping(
            gst_calc=calc_obj,
            tds_ded=None,
            itc=itc_obj,
            expense_account_id="ACC-EXP",
            ap_account_id="ACC-AP",
            input_gst_account_id="ACC-IN-GST",
            output_gst_account_id="ACC-OUT-GST",
            tds_payable_account_id="ACC-TDS",
        )
        assert sum(ln["debit_paise"] for ln in acct_lines) == sum(
            ln["credit_paise"] for ln in acct_lines
        )


def test_tds_regime_transition_cumulative_thresholds_certs_and_concurrency(pg_client):
    client, engine = pg_client
    ctx = _register_and_mfa(client, f"{_uid('tds')}@example.com", _uid("TDS Corp"))
    csrf = ctx["csrf"]
    org_id = ctx["org"]["id"]
    user_id = ctx["user"]["id"]

    with Session(engine) as s:
        set_tenant_context(s, org_id)
        v_pan = Vendor(
            id=_uid("V-PAN"), org_id=org_id, name="Contractor Co", pan_masked="******123F"
        )
        v_nopan = Vendor(id=_uid("V-NP"), org_id=org_id, name="NoPAN Co", pan_masked="", gstin="")
        s.add_all([v_pan, v_nopan])
        s.flush()

        dt = datetime(2026, 4, 1, tzinfo=UTC)
        invs = []
        for idx in range(7):
            inv = Invoice(
                id=_uid(f"INV-T{idx}"),
                org_id=org_id,
                vendor_id=v_pan.id,
                invoice_number=f"TDS-{idx}",
                normalized_invoice_number=f"TDS{idx}",
                invoice_date=dt,
                due_date=dt,
                subtotal_paise=2800000,
                tax_paise=0,
                total_paise=2800000,
            )
            invs.append(inv)
        inv_np = Invoice(
            id=_uid("INV-NP"),
            org_id=org_id,
            vendor_id=v_nopan.id,
            invoice_number="NP-001",
            normalized_invoice_number="NP001",
            invoice_date=dt,
            due_date=dt,
            subtotal_paise=5000000,
            tax_paise=0,
            total_paise=5000000,
        )
        s.add_all(invs + [inv_np])
        s.flush()
        v_pan_id = v_pan.id
        inv_ids = [i.id for i in invs]
        inv_np_id = inv_np.id
        s.commit()

    # 1. Earlier-event rule: credit 2026-04-05, payment 2026-03-31 -> it_act_1961 (194C, Form 26Q)
    t_old = client.post(
        f"/api/v1/tax/invoices/{inv_ids[0]}/compute-tds",
        headers={"X-CSRF-Token": csrf},
        json={
            "category_code": "TDS_CONTRACTOR",
            "credit_date": "2026-04-05",
            "payment_date": "2026-03-31",
            "gross_override_paise": 3500000,  # Rs 35,000 > Rs 30,000 single threshold
        },
    )
    assert t_old.status_code == 200, t_old.text
    assert t_old.json()["deduction"]["regime_code"] == "it_act_1961"
    assert t_old.json()["deduction"]["section_code"] == "194C"
    assert t_old.json()["deduction"]["return_form"] == "26Q"
    assert t_old.json()["deduction"]["tds_amount_paise"] == 70000  # 2% of 35,000

    # 2. Post-April 1, 2026: it_act_2025 (Section 393(1)-T6(i), TRACES 1017, Form 140)
    # Cumulative FY26-27 starts at 0; 3 invoices of Rs 28,000 stay under Rs 1,00,000 aggregate
    for i in (1, 2, 3):
        r = client.post(
            f"/api/v1/tax/invoices/{inv_ids[i]}/compute-tds",
            headers={"X-CSRF-Token": csrf},
            json={"category_code": "TDS_CONTRACTOR", "credit_date": "2026-04-10"},
        )
        assert r.status_code == 200
        assert r.json()["deduction"]["regime_code"] == "it_act_2025"
        assert r.json()["deduction"]["traces_payment_code"] == "1017"
        assert r.json()["deduction"]["return_form"] == "140"
        assert r.json()["deduction"]["tds_amount_paise"] == 0

    # 4th invoice of Rs 28,000 pushes cumulative FY to Rs 1,12,000 (> Rs 1,00,000) -> 2% deducted!
    t_cross = client.post(
        f"/api/v1/tax/invoices/{inv_ids[4]}/compute-tds",
        headers={"X-CSRF-Token": csrf},
        json={"category_code": "TDS_CONTRACTOR", "credit_date": "2026-04-12"},
    )
    assert t_cross.status_code == 200
    assert t_cross.json()["deduction"]["cumulative_fy_paise"] == 11200000
    assert t_cross.json()["deduction"]["tds_amount_paise"] == 56000

    # 3. Missing PAN -> 20% (2000 bps)
    t_np = client.post(
        f"/api/v1/tax/invoices/{inv_np_id}/compute-tds",
        headers={"X-CSRF-Token": csrf},
        json={"category_code": "TDS_PROFESSIONAL", "credit_date": "2026-04-15"},
    )
    assert t_np.status_code == 200
    assert t_np.json()["deduction"]["tds_rate_bps"] == 2000
    assert t_np.json()["deduction"]["tds_amount_paise"] == 1000000

    # 4. Lower deduction certificate (0.5% = 50 bps)
    cert = client.post(
        "/api/v1/tax/certificates",
        headers={"X-CSRF-Token": csrf},
        json={
            "vendor_id": v_pan_id,
            "certificate_number": "LDC-2026-001",
            "section_code": "393(1)-T6(i)",
            "reduced_rate_bps": 50,
            "valid_from": "2026-04-01",
            "valid_to": "2027-03-31",
            "limit_paise": 50000000,
        },
    )
    assert cert.status_code == 200
    t_cert = client.post(
        f"/api/v1/tax/invoices/{inv_ids[5]}/compute-tds",
        headers={"X-CSRF-Token": csrf},
        json={"category_code": "TDS_CONTRACTOR", "credit_date": "2026-04-20"},
    )
    assert t_cert.status_code == 200
    assert t_cert.json()["deduction"]["tds_rate_bps"] == 50

    # 5. Concurrent TDS calculation serialized by SELECT ... FOR UPDATE on Vendor
    def _run_tds(inv_id: str) -> int:
        with Session(engine) as s:
            set_tenant_context(s, org_id)
            _, ded = calculate_invoice_tds(
                s,
                org_id=org_id,
                invoice_id=inv_id,
                actor_user_id=user_id,
                category_code="TDS_CONTRACTOR",
                credit_date=date(2026, 5, 1),
            )
            cum = ded.cumulative_fy_paise if ded else 0
            s.commit()
            return cum

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run_tds, inv_ids[6])
        f2 = pool.submit(_run_tds, inv_ids[6])
        cums = [f1.result(), f2.result()]
    assert cums[0] == cums[1]  # Idempotent & concurrency-safe!


def test_rule_immutability_maker_checker_and_rls_isolation(pg_client):
    client, engine = pg_client
    ctx_a = _register_and_mfa(client, f"{_uid('txa')}@example.com", _uid("Tax Org A"))
    csrf_a = ctx_a["csrf"]
    org_a = ctx_a["org"]["id"]

    rules_res = client.get("/api/v1/tax/rules").json()
    active_rule = rules_res["items"][0]

    # Direct SQL UPDATE/DELETE on active tax rule rejected by trg_tax_rule_immutability
    with Session(engine) as s:
        set_tenant_context(s, org_a)
        with pytest.raises(DBAPIError):
            s.execute(
                text("UPDATE tax_rule_versions SET section_code = 'TAMPER' WHERE id = :id"),
                {"id": active_rule["id"]},
            )
            s.commit()
        s.rollback()

    # Maker-checker: creator cannot self-activate draft tax rule
    draft = client.post(
        "/api/v1/tax/rules",
        headers={"X-CSRF-Token": csrf_a},
        json={
            "regime_id": rules_res["regimes"][0]["id"],
            "category_id": rules_res["categories"][0]["id"],
            "regulatory_source_id": rules_res["sources"][0]["id"],
            "section_code": "393(1)-TEST",
            "effective_from": "2027-04-01",
            "description": "Draft rule",
        },
    )
    assert draft.status_code == 200
    self_act = client.post(
        f"/api/v1/tax/rules/{draft.json()['id']}/activate",
        headers={"X-CSRF-Token": csrf_a},
    )
    assert self_act.status_code == 403

    # Tenant B cannot see Tenant A's rules or calculations (RLS)
    _register_and_mfa(client, f"{_uid('txb')}@example.com", _uid("Tax Org B"))
    rules_b = client.get("/api/v1/tax/rules").json()["items"]
    assert all(r["id"] != draft.json()["id"] for r in rules_b)

    # AP_ANALYST cannot activate tax rules
    settings = get_settings()
    anl_id = _uid("usr-anl")
    fam_id = _uid("sf-anl")
    with Session(engine) as s:
        s.add(
            User(
                id=anl_id,
                email=f"{_uid('anl')}@example.com",
                full_name="Analyst",
                password_hash=hash_password("Pass!12345"),
                is_active=True,
            )
        )
        s.flush()
        set_tenant_context(s, org_a)
        s.add(
            OrganizationMembership(
                id=_uid("ma"), org_id=org_a, user_id=anl_id, role="AP_ANALYST", status="active"
            )
        )
        s.add(SessionFamily(id=fam_id, user_id=anl_id, org_id=org_a))
        s.commit()
    anl_jwt = create_access_token(
        settings=settings,
        user_id=anl_id,
        org_id=org_a,
        role="AP_ANALYST",
        family_id=fam_id,
        mfa_verified=False,
    )
    client.cookies.set("ll_access_token", anl_jwt)
    forb = client.post(
        f"/api/v1/tax/rules/{draft.json()['id']}/activate",
        headers={"X-CSRF-Token": client.cookies.get("ll_csrf_token") or ""},
    )
    assert forb.status_code == 403


def test_erp_d_step0_first_time_concurrent_tds_and_ca_review_gate(pg_client):
    client, engine = pg_client
    ctx = _register_and_mfa(client, f"{_uid('step0d')}@example.com", _uid("Step0D Org"))
    org_id = ctx["org"]["id"]
    user_id = ctx["user"]["id"]

    # Brand new vendor with 0 prior TDS deductions; 2 concurrent invoices of Rs 60,000 each
    # (Rs 60k > 30k single threshold for 194C/393, cumulative must be 60k and 120k, never both 60k)
    with Session(engine) as s:
        set_tenant_context(s, org_id)
        v = Vendor(
            id=_uid("V-NEW"), org_id=org_id, name="New Concurrent Vendor", pan_masked="******999Z"
        )
        s.add(v)
        s.flush()
        dt = datetime(2026, 6, 1, tzinfo=UTC)
        i1 = Invoice(
            id=_uid("INV-C1"),
            org_id=org_id,
            vendor_id=v.id,
            invoice_number="CONC-1",
            normalized_invoice_number="CONC1",
            invoice_date=dt,
            due_date=dt,
            subtotal_paise=6000000,
            tax_paise=0,
            total_paise=6000000,
        )
        i2 = Invoice(
            id=_uid("INV-C2"),
            org_id=org_id,
            vendor_id=v.id,
            invoice_number="CONC-2",
            normalized_invoice_number="CONC2",
            invoice_date=dt,
            due_date=dt,
            subtotal_paise=6000000,
            tax_paise=0,
            total_paise=6000000,
        )
        s.add_all([i1, i2])
        s.flush()
        i1_id, i2_id = i1.id, i2.id
        s.commit()

    def _run_first_tds(inv_id: str) -> int:
        with Session(engine) as s:
            set_tenant_context(s, org_id)
            _, ded = calculate_invoice_tds(
                s,
                org_id=org_id,
                invoice_id=inv_id,
                actor_user_id=user_id,
                category_code="TDS_CONTRACTOR",
                credit_date=date(2026, 6, 1),
            )
            cum = ded.cumulative_fy_paise if ded else 0
            s.commit()
            return cum

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run_first_tds, i1_id)
        f2 = pool.submit(_run_first_tds, i2_id)
        results = sorted([f1.result(), f2.result()])
    assert results == [6000000, 12000000]

    # Verify pending_ca_review blocks real posting unless allow_synthetic_demo=True
    from app.models.entities import TaxCalculation
    from app.services.tax import ensure_tax_rule_authorized_for_posting

    with Session(engine) as s:
        set_tenant_context(s, org_id)
        calc = s.exec(
            select(TaxCalculation).where(
                TaxCalculation.org_id == org_id, TaxCalculation.invoice_id == i1_id
            )
        ).one()
        with pytest.raises(Exception) as exc:
            ensure_tax_rule_authorized_for_posting(
                s, org_id=org_id, calc=calc, allow_synthetic_demo=False
            )
        assert exc.value.code == "CA_REVIEW_REQUIRED"
        with pytest.raises(Exception) as denied:
            ensure_tax_rule_authorized_for_posting(
                s, org_id=org_id, calc=calc, allow_synthetic_demo=True
            )
        assert denied.value.code == "SYNTHETIC_DEMO_NOT_AUTHORIZED"
        get_settings().synthetic_demo_org_ids += "," + org_id
        ensure_tax_rule_authorized_for_posting(
            s, org_id=org_id, calc=calc, allow_synthetic_demo=True
        )
