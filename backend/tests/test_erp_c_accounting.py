from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlmodel import Session

from app.core.config import get_settings
from app.core.database import create_db_engine, get_session
from app.core.security import create_access_token, hash_password
from app.core.tenant import set_tenant_context
from app.main import create_app
from app.models.entities import (
    Organization,
    OrganizationMembership,
    SessionFamily,
    User,
)
from app.services.accounting import (
    convert_to_functional_paise,
    post_journal,
    post_source_event,
    transition_period_status,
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


def _register_and_mfa(
    client: TestClient, email: str, org_name: str, full_name: str = "Controller User"
) -> dict:
    res = client.post(
        "/api/v1/auth/register-org",
        json={
            "organization_name": org_name,
            "full_name": full_name,
            "email": email,
            "password": "StrongPassword!123",
        },
    )
    assert res.status_code in (200, 201), res.text
    csrf = client.cookies.get("ll_csrf_token")
    assert csrf

    # Enroll + verify MFA for privileged FINANCE_ADMIN actions
    setup = client.post("/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": csrf})
    assert setup.status_code == 200, setup.text
    import pyotp

    code = pyotp.TOTP(setup.json()["secret"]).now()
    verify = client.post(
        "/api/v1/auth/mfa/enable",
        headers={"X-CSRF-Token": csrf},
        json={"code": code},
    )
    assert verify.status_code == 200, verify.text
    csrf = client.cookies.get("ll_csrf_token") or csrf
    return {"csrf": csrf, "org": res.json()["organization"], "user": res.json()["user"]}


def test_coa_hierarchy_and_delete_protection(pg_client):
    client, _ = pg_client
    ctx = _register_and_mfa(client, f"{_uid('coa')}@example.com", _uid("COA Corp"))
    csrf = ctx["csrf"]

    # Starter COA seeded automatically on register-org
    accts_res = client.get("/api/v1/accounting/accounts")
    assert accts_res.status_code == 200
    items = accts_res.json()["items"]
    assert len(items) >= 17
    assets_group = next(a for a in items if a["code"] == "1000")
    assert assets_group["is_postable"] is False
    cash = next(a for a in items if a["code"] == "1100")
    assert cash["parent_account_id"] == assets_group["id"]

    # Type mismatch rejected
    bad_child = client.post(
        "/api/v1/accounting/accounts",
        headers={"X-CSRF-Token": csrf},
        json={
            "code": "1999",
            "name": "Wrong Type Child",
            "account_type": "expense",
            "parent_account_id": assets_group["id"],
        },
    )
    assert bad_child.status_code == 422

    # Valid child created, then circular hierarchy rejected
    good_child = client.post(
        "/api/v1/accounting/accounts",
        headers={"X-CSRF-Token": csrf},
        json={
            "code": "1150",
            "name": "Petty Cash",
            "account_type": "asset",
            "parent_account_id": cash["id"],
        },
    )
    assert good_child.status_code == 200, good_child.text
    child_id = good_child.json()["id"]

    circ = client.patch(
        f"/api/v1/accounting/accounts/{cash['id']}",
        headers={"X-CSRF-Token": csrf},
        json={"parent_account_id": child_id},
    )
    assert circ.status_code == 422

    # Deleting unused leaf succeeds; deleting parent with children fails
    del_parent = client.delete(
        f"/api/v1/accounting/accounts/{cash['id']}",
        headers={"X-CSRF-Token": csrf},
    )
    assert del_parent.status_code == 409

    del_child = client.delete(
        f"/api/v1/accounting/accounts/{child_id}",
        headers={"X-CSRF-Token": csrf},
    )
    assert del_child.status_code == 200


def test_journal_lifecycle_invariants_reversal_gl_and_trial_balance(pg_client):
    client, engine = pg_client
    ctx = _register_and_mfa(client, f"{_uid('jrn')}@example.com", _uid("Ledger Corp"))
    csrf = ctx["csrf"]

    accts = client.get("/api/v1/accounting/accounts").json()["items"]
    cash = next(a for a in accts if a["code"] == "1100")
    equity_offset = next(a for a in accts if a["code"] == "3200")
    expense = next(a for a in accts if a["code"] == "5300")
    assets_group = next(a for a in accts if a["code"] == "1000")

    # Create Fiscal Year 2026-27
    fy_res = client.post(
        "/api/v1/accounting/fiscal-years",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "FY 2026-27",
            "start_date": "2026-04-01",
            "end_date": "2027-03-31",
            "auto_generate_monthly": True,
        },
    )
    assert fy_res.status_code == 200, fy_res.text
    periods = fy_res.json()["periods"]
    assert len(periods) == 12
    apr_period = periods[0]
    may_period = periods[1]

    # Non-postable group account rejected
    non_postable = client.post(
        "/api/v1/accounting/journals",
        headers={"X-CSRF-Token": csrf},
        json={
            "journal_type": "manual",
            "transaction_date": "2026-04-05",
            "period_id": apr_period["id"],
            "description": "Invalid group posting",
            "lines": [
                {"account_id": assets_group["id"], "debit_paise": 10000, "credit_paise": 0},
                {"account_id": equity_offset["id"], "debit_paise": 0, "credit_paise": 10000},
            ],
        },
    )
    assert non_postable.status_code == 422

    # Unbalanced draft can be saved, but posting it is rejected
    unbal = client.post(
        "/api/v1/accounting/journals",
        headers={"X-CSRF-Token": csrf},
        json={
            "journal_type": "manual",
            "transaction_date": "2026-04-05",
            "period_id": apr_period["id"],
            "description": "Unbalanced draft",
            "lines": [
                {"account_id": cash["id"], "debit_paise": 10000, "credit_paise": 0},
                {"account_id": equity_offset["id"], "debit_paise": 0, "credit_paise": 9000},
            ],
        },
    )
    assert unbal.status_code == 200
    unbal_id = unbal.json()["id"]
    assert unbal.json()["is_balanced"] is False

    post_unbal = client.post(
        f"/api/v1/accounting/journals/{unbal_id}/post",
        headers={"X-CSRF-Token": csrf},
        json={},
    )
    assert post_unbal.status_code == 422

    # Draft journals must NOT appear in Trial Balance
    tb_before = client.get("/api/v1/reports/trial-balance").json()
    assert tb_before["rows"] == []

    # Post opening balance journal in April (Rs 10,000.00 = 1,000,000 paise)
    ob_res = client.post(
        "/api/v1/accounting/journals",
        headers={"X-CSRF-Token": csrf},
        json={
            "journal_type": "opening_balance",
            "transaction_date": "2026-04-01",
            "period_id": apr_period["id"],
            "description": "Opening Cash Balance",
            "lines": [
                {"account_id": cash["id"], "debit_paise": 1000000, "credit_paise": 0},
                {"account_id": equity_offset["id"], "debit_paise": 0, "credit_paise": 1000000},
            ],
        },
    )
    assert ob_res.status_code == 200
    ob_id = ob_res.json()["id"]
    post_ob = client.post(
        f"/api/v1/accounting/journals/{ob_id}/post",
        headers={"X-CSRF-Token": csrf},
        json={},
    )
    assert post_ob.status_code == 200
    assert post_ob.json()["status"] == "posted"

    # Referenced account cannot be deleted
    del_used = client.delete(
        f"/api/v1/accounting/accounts/{cash['id']}",
        headers={"X-CSRF-Token": csrf},
    )
    assert del_used.status_code == 409

    # Posted journal cannot be edited via API
    edit_posted = client.patch(
        f"/api/v1/accounting/journals/{ob_id}",
        headers={"X-CSRF-Token": csrf},
        json={"description": "Tampered"},
    )
    assert edit_posted.status_code == 409

    # Multi-currency journal in May: USD 100.00 (10000 cents) @ 83.505000 -> 835050 paise
    fx_res = client.post(
        "/api/v1/accounting/journals",
        headers={"X-CSRF-Token": csrf},
        json={
            "journal_type": "manual",
            "transaction_date": "2026-05-10",
            "period_id": may_period["id"],
            "description": "Cloud Hosting USD",
            "currency": "USD",
            "exchange_rate": "83.505000",
            "lines": [
                {"account_id": expense["id"], "debit_paise": 10000, "credit_paise": 0},
                {"account_id": cash["id"], "debit_paise": 0, "credit_paise": 10000},
            ],
        },
    )
    assert fx_res.status_code == 200, fx_res.text
    fx_id = fx_res.json()["id"]
    post_fx = client.post(
        f"/api/v1/accounting/journals/{fx_id}/post",
        headers={"X-CSRF-Token": csrf},
        json={},
    )
    assert post_fx.status_code == 200
    assert post_fx.json()["total_functional_debit_paise"] == 835050

    # GL for Cash in May: Opening = 1,000,000, Credit = 835,050, Closing = 164,950
    gl = client.get(
        f"/api/v1/accounting/ledger?account_id={cash['id']}&from_date=2026-05-01&to_date=2026-05-31"
    ).json()
    assert gl["opening_balance_paise"] == 1000000
    assert gl["period_credits_paise"] == 835050
    assert gl["closing_balance_paise"] == 164950
    assert gl["items"][0]["running_balance_paise"] == 164950

    csv_res = client.get(
        f"/api/v1/accounting/ledger/export.csv?account_id={cash['id']}&from_date=2026-05-01&to_date=2026-05-31"
    )
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]

    # Reverse the May journal, verify Trial Balance returns Cash to 1,000,000
    rev_res = client.post(
        f"/api/v1/accounting/journals/{fx_id}/reverse",
        headers={"X-CSRF-Token": csrf},
        json={"reversal_date": "2026-05-11", "period_id": may_period["id"]},
    )
    assert rev_res.status_code == 200, rev_res.text
    assert rev_res.json()["original"]["status"] == "reversed"
    assert rev_res.json()["reversal"]["status"] == "posted"

    # Double reversal rejected
    rev_again = client.post(
        f"/api/v1/accounting/journals/{fx_id}/reverse",
        headers={"X-CSRF-Token": csrf},
        json={"reversal_date": "2026-05-11", "period_id": may_period["id"]},
    )
    assert rev_again.status_code == 409

    tb = client.get("/api/v1/reports/trial-balance").json()
    assert tb["is_balanced"] is True
    assert tb["total_closing_debit_paise"] == tb["total_closing_credit_paise"] == 1000000

    # Close April period -> posting into closed period rejected -> reopen -> lock
    close_apr = client.post(
        f"/api/v1/accounting/periods/{apr_period['id']}/close",
        headers={"X-CSRF-Token": csrf},
        json={"reason": "Month-end close"},
    )
    assert close_apr.status_code == 200
    assert close_apr.json()["status"] == "closed"

    post_closed = client.post(
        f"/api/v1/accounting/journals/{unbal_id}/post",
        headers={"X-CSRF-Token": csrf},
        json={},
    )
    assert post_closed.status_code == 409

    lock_apr = client.post(
        f"/api/v1/accounting/periods/{apr_period['id']}/lock",
        headers={"X-CSRF-Token": csrf},
        json={"reason": "Audit lock"},
    )
    assert lock_apr.status_code == 200
    assert lock_apr.json()["status"] == "locked"

    reopen_locked = client.post(
        f"/api/v1/accounting/periods/{apr_period['id']}/reopen",
        headers={"X-CSRF-Token": csrf},
        json={},
    )
    assert reopen_locked.status_code == 409

    # Direct PostgreSQL trigger enforcement checks (bypassing service layer)
    org_id = ctx["org"]["id"]
    with Session(engine) as s:
        set_tenant_context(s, org_id)
        # 1. Direct UPDATE on posted journal rejected by trg_journals_immutability
        with pytest.raises(DBAPIError):
            s.execute(
                text("UPDATE journals SET description = 'SQL Tamper' WHERE id = :id"),
                {"id": ob_id},
            )
            s.commit()
        s.rollback()

        set_tenant_context(s, org_id)
        # 2. Direct DELETE on posted journal line rejected by trg_jlines_immutability
        with pytest.raises(DBAPIError):
            s.execute(
                text("DELETE FROM journal_lines WHERE journal_id = :id"),
                {"id": ob_id},
            )
            s.commit()
        s.rollback()

        set_tenant_context(s, org_id)
        # 3. Direct INSERT into posted journal_lines rejected by trg_jlines_immutability
        with pytest.raises(DBAPIError):
            s.execute(
                text(
                    "INSERT INTO journal_lines (id, org_id, journal_id, line_number, account_id, "
                    "debit_paise, credit_paise, transaction_currency, functional_debit_paise, "
                    "functional_credit_paise) VALUES (:lid, :org_id, :jid, 99, :aid, 100, 0, "
                    "'INR', 100, 0)"
                ),
                {"lid": _uid("jl-bad"), "org_id": org_id, "jid": ob_id, "aid": cash["id"]},
            )
            s.commit()
        s.rollback()


def test_postgres_deferred_trigger_rejects_unbalanced_direct_insert(pg_engine):
    org_id = _uid("org-trig")
    user_id = _uid("usr-trig")
    with Session(pg_engine) as s:
        s.add(Organization(id=org_id, name="Trig Org", slug=_uid("trig"), status="active"))
        s.add(
            User(
                id=user_id,
                email=f"{_uid('t')}@example.com",
                full_name="Trig User",
                password_hash=hash_password("Pass!12345"),
                is_active=True,
            )
        )
        s.flush()
        set_tenant_context(s, org_id)
        s.add(
            OrganizationMembership(
                id=_uid("mem"),
                org_id=org_id,
                user_id=user_id,
                role="FINANCE_ADMIN",
                status="active",
            )
        )
        s.commit()

    # Create FY + accounts, then attempt direct SQL insert of posted journal with unbalanced lines
    with Session(pg_engine) as s:
        set_tenant_context(s, org_id)
        from app.services.accounting import create_fiscal_year_with_periods, seed_starter_coa

        accts = seed_starter_coa(s, org_id, actor_user_id=user_id)
        _, periods = create_fiscal_year_with_periods(
            s,
            org_id=org_id,
            actor_user_id=user_id,
            name="FY26",
            start_date=date(2026, 4, 1),
            end_date=date(2026, 4, 30),
        )
        cash_id = next(a.id for a in accts if a.code == "1100")
        eq_id = next(a.id for a in accts if a.code == "3200")
        per_id = periods[0].id
        s.commit()

    with Session(pg_engine) as s:
        set_tenant_context(s, org_id)
        jid = _uid("jrn-bad")
        s.execute(
            text(
                "INSERT INTO journals (id, org_id, journal_number, journal_type, transaction_date, "
                "period_id, description, currency, exchange_rate, status, created_by_user_id) "
                "VALUES (:id, :org_id, :num, 'manual', '2026-04-02', :pid, 'Unbal SQL', "
                "'INR', 1, 'draft', :uid)"
            ),
            {"id": jid, "org_id": org_id, "num": _uid("JN"), "pid": per_id, "uid": user_id},
        )
        s.execute(
            text(
                "INSERT INTO journal_lines (id, org_id, journal_id, line_number, account_id, "
                "debit_paise, credit_paise, transaction_currency, functional_debit_paise, "
                "functional_credit_paise) "
                "VALUES (:l1, :org_id, :jid, 1, :a1, 5000, 0, 'INR', 5000, 0), "
                "(:l2, :org_id, :jid, 2, :a2, 0, 4000, 'INR', 0, 4000)"
            ),
            {
                "l1": _uid("jl1"),
                "l2": _uid("jl2"),
                "org_id": org_id,
                "jid": jid,
                "a1": cash_id,
                "a2": eq_id,
            },
        )
        s.execute(
            text("UPDATE journals SET status = 'posted' WHERE id = :id"),
            {"id": jid},
        )
        with pytest.raises((ProgrammingError, IntegrityError)):
            s.commit()
        s.rollback()


def test_source_idempotency_concurrency_and_maker_checker(pg_engine):
    org_id = _uid("org-conc")
    maker_id = _uid("usr-maker")
    checker_id = _uid("usr-checker")
    with Session(pg_engine) as s:
        s.add(Organization(id=org_id, name="Conc Org", slug=_uid("conc"), status="active"))
        s.add(
            User(
                id=maker_id,
                email=f"{_uid('m')}@example.com",
                full_name="Maker",
                password_hash=hash_password("Pass!12345"),
                is_active=True,
            )
        )
        s.add(
            User(
                id=checker_id,
                email=f"{_uid('c')}@example.com",
                full_name="Checker",
                password_hash=hash_password("Pass!12345"),
                is_active=True,
            )
        )
        s.flush()
        set_tenant_context(s, org_id)
        s.add(
            OrganizationMembership(
                id=_uid("mm"), org_id=org_id, user_id=maker_id, role="AP_ANALYST", status="active"
            )
        )
        s.add(
            OrganizationMembership(
                id=_uid("mc"), org_id=org_id, user_id=checker_id, role="CONTROLLER", status="active"
            )
        )

        from app.services.accounting import (
            create_draft_journal,
            create_fiscal_year_with_periods,
            seed_starter_coa,
        )

        accts = seed_starter_coa(s, org_id, actor_user_id=checker_id)
        _, periods = create_fiscal_year_with_periods(
            s,
            org_id=org_id,
            actor_user_id=checker_id,
            name="FY26C",
            start_date=date(2026, 4, 1),
            end_date=date(2026, 5, 31),
        )
        cash_id = next(a.id for a in accts if a.code == "1100")
        exp_id = next(a.id for a in accts if a.code == "5200")
        p1_id = periods[0].id
        p2_id = periods[1].id

        draft, _ = create_draft_journal(
            s,
            org_id=org_id,
            user_id=maker_id,
            journal_type="manual",
            transaction_date=date(2026, 4, 10),
            period_id=p1_id,
            description="Maker-checker test",
            lines=[
                {"account_id": exp_id, "debit_paise": 25000, "credit_paise": 0},
                {"account_id": cash_id, "debit_paise": 0, "credit_paise": 25000},
            ],
        )
        draft_id = draft.id
        s.commit()

    # Maker-checker rejects self-posting, allows checker
    with Session(pg_engine) as s:
        set_tenant_context(s, org_id)
        with pytest.raises(Exception) as exc:
            post_journal(
                s,
                org_id=org_id,
                journal_id=draft_id,
                posted_by_user_id=maker_id,
                require_maker_checker=True,
            )
        assert exc.value.code == "MAKER_CHECKER_VIOLATION"
        s.rollback()

    with Session(pg_engine) as s:
        set_tenant_context(s, org_id)
        posted, _ = post_journal(
            s,
            org_id=org_id,
            journal_id=draft_id,
            posted_by_user_id=checker_id,
            require_maker_checker=True,
        )
        assert posted.status == "posted"
        s.commit()

    # Idempotent source posting + concurrent race
    idem_key = f"ap-inv-{_uid('src')}"
    with Session(pg_engine) as s:
        set_tenant_context(s, org_id)
        j1, _, dup1 = post_source_event(
            s,
            org_id=org_id,
            actor_user_id=checker_id,
            source_type="ap_invoice",
            source_id="INV-100",
            idempotency_key=idem_key,
            transaction_date=date(2026, 4, 15),
            period_id=p1_id,
            description="Source AP Invoice",
            lines=[
                {"account_id": exp_id, "debit_paise": 50000, "credit_paise": 0},
                {"account_id": cash_id, "debit_paise": 0, "credit_paise": 50000},
            ],
        )
        j1_id = j1.id
        assert dup1 is False
        s.commit()

    with Session(pg_engine) as s:
        set_tenant_context(s, org_id)
        j2, _, dup2 = post_source_event(
            s,
            org_id=org_id,
            actor_user_id=checker_id,
            source_type="ap_invoice",
            source_id="INV-100",
            idempotency_key=idem_key,
            transaction_date=date(2026, 4, 15),
            period_id=p1_id,
            description="Source AP Invoice",
            lines=[
                {"account_id": exp_id, "debit_paise": 50000, "credit_paise": 0},
                {"account_id": cash_id, "debit_paise": 0, "credit_paise": 50000},
            ],
        )
        assert dup2 is True
        assert j2.id == j1_id
        s.commit()

    # Concurrent posting vs closing period p2: commits before close or rejects with PERIOD_NOT_OPEN
    with Session(pg_engine) as s:
        set_tenant_context(s, org_id)
        d2, _ = create_draft_journal(
            s,
            org_id=org_id,
            user_id=maker_id,
            journal_type="manual",
            transaction_date=date(2026, 5, 10),
            period_id=p2_id,
            description="Race period close",
            lines=[
                {"account_id": exp_id, "debit_paise": 15000, "credit_paise": 0},
                {"account_id": cash_id, "debit_paise": 0, "credit_paise": 15000},
            ],
        )
        d2_id = d2.id
        s.commit()

    def _do_post():
        with Session(pg_engine) as s:
            set_tenant_context(s, org_id)
            try:
                post_journal(s, org_id=org_id, journal_id=d2_id, posted_by_user_id=checker_id)
                s.commit()
                return "posted"
            except Exception as e:
                s.rollback()
                return str(e)

    def _do_close():
        with Session(pg_engine) as s:
            set_tenant_context(s, org_id)
            transition_period_status(
                s, org_id=org_id, period_id=p2_id, actor_user_id=checker_id, target_status="closed"
            )
            s.commit()
            return "closed"

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_post = pool.submit(_do_post)
        f_close = pool.submit(_do_close)
        r_post = f_post.result()
        r_close = f_close.result()

    assert r_close == "closed"
    assert r_post == "posted" or "PERIOD_NOT_OPEN" in r_post


def test_cross_tenant_accounting_isolation_and_rbac(pg_client):
    client, engine = pg_client
    ctx_a = _register_and_mfa(client, f"{_uid('ta')}@example.com", _uid("Tenant A"))
    accts_a = client.get("/api/v1/accounting/accounts").json()["items"]
    cash_a = next(a for a in accts_a if a["code"] == "1100")

    # Tenant B cannot see or reference Tenant A's accounts
    _register_and_mfa(client, f"{_uid('tb')}@example.com", _uid("Tenant B"))
    accts_b = client.get("/api/v1/accounting/accounts").json()["items"]
    assert all(a["org_id"] != ctx_a["org"]["id"] for a in accts_b)
    assert all(a["id"] != cash_a["id"] for a in accts_b)

    # Also test AP_ANALYST cannot post journals (RBAC)
    settings = get_settings()
    org_b_id = accts_b[0]["org_id"]
    analyst_id = _uid("usr-anl")
    fam_id = _uid("sf-anl")
    with Session(engine) as s:
        s.add(
            User(
                id=analyst_id,
                email=f"{_uid('anl')}@example.com",
                full_name="Analyst",
                password_hash=hash_password("Pass!12345"),
                is_active=True,
            )
        )
        s.flush()
        set_tenant_context(s, org_b_id)
        s.add(
            OrganizationMembership(
                id=_uid("ma"),
                org_id=org_b_id,
                user_id=analyst_id,
                role="AP_ANALYST",
                status="active",
            )
        )
        s.add(SessionFamily(id=fam_id, user_id=analyst_id, org_id=org_b_id))
        s.commit()

    analyst_jwt = create_access_token(
        settings=settings,
        user_id=analyst_id,
        org_id=org_b_id,
        role="AP_ANALYST",
        family_id=fam_id,
        mfa_verified=False,
    )
    client.cookies.set("ll_access_token", analyst_jwt)
    csrf_b = client.cookies.get("ll_csrf_token") or ""
    forbidden_post = client.post(
        "/api/v1/accounting/journals/JRN-NONEXISTENT/post",
        headers={"X-CSRF-Token": csrf_b},
        json={},
    )
    assert forbidden_post.status_code == 403


def test_decimal_rounding_half_up():
    assert convert_to_functional_paise(10000, Decimal("83.505000")) == 835050
    assert convert_to_functional_paise(1, Decimal("1.500000")) == 2
