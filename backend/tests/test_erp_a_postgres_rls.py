"""Live PostgreSQL 16 RLS, multi-tenancy, authentication, and RBAC integration tests.

These tests run against an actual PostgreSQL 16 instance using the restricted
non-owner ``ledgerloop_app`` role (``NOBYPASSRLS``). They do NOT use SQLite or
mocked DB sessions for RLS verification.
"""

from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlmodel import Session, select

from app.core.auth import CSRF_COOKIE as CSRF_COOKIE_NAME
from app.core.config import get_settings
from app.core.database import create_db_engine, get_session
from app.core.tenant import clear_tenant_context, set_tenant_context
from app.integrations.hindsight import HindsightAdapter
from app.main import app
from app.models.entities import (
    Decision,
    ExceptionCase,
    Invoice,
    MemoryOperation,
    Organization,
    Vendor,
)
from app.services.memory import get_tenant_bank_id, process_single_operation

POSTGRES_APP_URL = os.getenv(
    "POSTGRES_TEST_URL",
    "postgresql+psycopg://ledgerloop_app:app_dev_password@127.0.0.1:55432/ledgerloop_erp",
)
POSTGRES_MIGRATOR_URL = os.getenv(
    "POSTGRES_MIGRATION_URL",
    "postgresql+psycopg://ledgerloop_migrator:migrator_dev_password@127.0.0.1:55432/ledgerloop_erp",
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
def pg_engines():
    app_engine = create_db_engine(POSTGRES_APP_URL)
    mig_engine = create_db_engine(POSTGRES_MIGRATOR_URL)
    yield app_engine, mig_engine
    app_engine.dispose()
    mig_engine.dispose()


@pytest.fixture()
def pg_client(pg_engines, monkeypatch):
    app_engine, _ = pg_engines

    monkeypatch.setattr("app.main.init_db", lambda *a, **kw: None)
    monkeypatch.setattr("app.main.seed_demo_data", lambda *a, **kw: None)

    def _override_session():
        with Session(app_engine) as session:
            yield session

    app.dependency_overrides[get_session] = _override_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def _seed_tenant_rows(app_engine, org_id: str, suffix: str) -> dict[str, str]:
    vendor_id = f"VND-{suffix}"
    invoice_id = f"INV-{suffix}"
    case_id = f"EXC-{suffix}"
    now = datetime.now(UTC)
    with Session(app_engine) as session:
        set_tenant_context(session, org_id)
        session.add(
            Vendor(
                id=vendor_id,
                org_id=org_id,
                name=f"Vendor {suffix}",
                registration_status="registered",
                written_terms="Net 30",
            )
        )
        session.flush()
        session.add(
            Invoice(
                id=invoice_id,
                org_id=org_id,
                vendor_id=vendor_id,
                invoice_number=f"INVNUM-{suffix}",
                normalized_invoice_number=f"INVNUM{suffix}".upper(),
                invoice_date=now,
                due_date=now + timedelta(days=30),
                subtotal_paise=1000000,
                tax_paise=180000,
                total_paise=1180000,
            )
        )
        session.flush()
        session.add(
            ExceptionCase(
                id=case_id,
                org_id=org_id,
                invoice_id=invoice_id,
                vendor_id=vendor_id,
                primary_type="price_variance",
                findings_json=[{"type": "price_variance", "detail": f"Variance for {suffix}"}],
                severity="medium",
                status="open",
            )
        )
        session.commit()
    return {"vendor_id": vendor_id, "invoice_id": invoice_id, "case_id": case_id}


def _create_org_via_api(
    client: TestClient, slug: str, email: str, password: str = "StrongPass123!"
):
    resp = client.post(
        "/api/v1/auth/register-org",
        json={
            "organization_name": f"Org {slug}",
            "full_name": f"Admin {slug}",
            "email": email,
            "password": password,
        },
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def test_postgres_role_and_alembic_head(pg_engines):
    app_engine, mig_engine = pg_engines
    with mig_engine.connect() as conn:
        role_row = conn.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'ledgerloop_app'")
        ).one()
        assert role_row[0] is False
        assert role_row[1] is False

        alembic_ver = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert alembic_ver in (
            "0001_erp_a",
            "0002_erp_b",
            "0003_erp_c",
            "0004_erp_d",
            "0005_erp_e",
            "0006_erp_f",
            "0007_erp_g",
            "0008_erp_h",
        )

        rls_tables = conn.execute(
            text(
                "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND rowsecurity = true"
            )
        ).scalar_one()
        assert rls_tables >= 16

    with app_engine.connect() as conn:
        current_user = conn.execute(text("SELECT current_user")).scalar_one()
        assert current_user == "ledgerloop_app"


def test_rls_fail_closed_missing_and_empty_context(pg_engines):
    app_engine, mig_engine = pg_engines
    org_a = _uid("org-a")
    with Session(mig_engine) as s:
        s.add(Organization(id=org_a, name="Org A", slug=org_a))
        s.commit()

    _seed_tenant_rows(app_engine, org_a, _uid("A"))

    # Missing tenant context -> 0 rows on SELECT, fail on INSERT
    with Session(app_engine) as session:
        rows = session.exec(select(ExceptionCase)).all()
        assert rows == []
        session.add(
            Vendor(
                id=_uid("VND-FAIL"),
                org_id=org_a,
                name="Should Fail",
            )
        )
        with pytest.raises(ProgrammingError):
            session.commit()
        session.rollback()

    # Empty string tenant context -> fail-closed
    with Session(app_engine) as session:
        clear_tenant_context(session)
        rows = session.exec(select(Vendor)).all()
        assert rows == []


def test_rls_cross_tenant_read_insert_update_delete_and_fk(pg_engines):
    app_engine, mig_engine = pg_engines
    org_a = _uid("org-rls-a")
    org_b = _uid("org-rls-b")
    with Session(mig_engine) as s:
        s.add(Organization(id=org_a, name="RLS Org A", slug=org_a))
        s.add(Organization(id=org_b, name="RLS Org B", slug=org_b))
        s.commit()

    rows_a = _seed_tenant_rows(app_engine, org_a, _uid("RA"))
    rows_b = _seed_tenant_rows(app_engine, org_b, _uid("RB"))

    # 1. Cross-tenant READ: while scoped to org_a, org_b rows are invisible
    with Session(app_engine) as session:
        set_tenant_context(session, org_a)
        seen_ids = {c.id for c in session.exec(select(ExceptionCase)).all()}
        assert rows_a["case_id"] in seen_ids
        assert rows_b["case_id"] not in seen_ids

    # 2. Cross-tenant INSERT: while scoped to org_a, inserting org_b row fails WITH CHECK
    with Session(app_engine) as session:
        set_tenant_context(session, org_a)
        session.add(
            Vendor(
                id=_uid("VND-CROSS"),
                org_id=org_b,
                name="Cross Insert",
            )
        )
        with pytest.raises(ProgrammingError):
            session.commit()
        session.rollback()

    # 3. Cross-tenant UPDATE: while scoped to org_a, updating org_b row affects 0 rows
    with Session(app_engine) as session:
        set_tenant_context(session, org_a)
        res = session.execute(
            text("UPDATE exception_cases SET status = 'tampered' WHERE id = :cid"),
            {"cid": rows_b["case_id"]},
        )
        assert res.rowcount == 0
        session.commit()

    # 4. Cross-tenant DELETE: while scoped to org_a, deleting org_b row affects 0 rows
    with Session(app_engine) as session:
        set_tenant_context(session, org_a)
        res = session.execute(
            text("DELETE FROM exception_cases WHERE id = :cid"),
            {"cid": rows_b["case_id"]},
        )
        assert res.rowcount == 0
        session.commit()

    # Verify org_b row intact
    with Session(app_engine) as session:
        set_tenant_context(session, org_b)
        b_case = session.get(ExceptionCase, rows_b["case_id"])
        assert b_case is not None
        assert b_case.status == "open"

    # 5. Cross-tenant composite FK reference: org_a case referencing org_b invoice fails FK
    with Session(app_engine) as session:
        set_tenant_context(session, org_a)
        session.add(
            ExceptionCase(
                id=_uid("EXC-BADFK"),
                org_id=org_a,
                invoice_id=rows_b["invoice_id"],
                vendor_id=rows_a["vendor_id"],
                primary_type="price_variance",
                severity="high",
                status="open",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_rls_connection_pool_reuse_and_concurrency(pg_engines):
    _, mig_engine = pg_engines
    org_a = _uid("org-pool-a")
    org_b = _uid("org-pool-b")
    with Session(mig_engine) as s:
        s.add(Organization(id=org_a, name="Pool A", slug=org_a))
        s.add(Organization(id=org_b, name="Pool B", slug=org_b))
        s.commit()

    # Single-connection pool forces physical connection reuse across transactions
    tiny_pool = create_db_engine(POSTGRES_APP_URL)
    # Dispose and recreate with pool_size=1 via sqlalchemy directly
    from sqlalchemy import create_engine

    single_conn_engine = create_engine(POSTGRES_APP_URL, pool_size=1, max_overflow=0)
    try:
        rows_a = _seed_tenant_rows(single_conn_engine, org_a, _uid("PA"))
        rows_b = _seed_tenant_rows(single_conn_engine, org_b, _uid("PB"))

        with Session(single_conn_engine) as s1:
            set_tenant_context(s1, org_a)
            assert {c.id for c in s1.exec(select(ExceptionCase)).all()} == {rows_a["case_id"]}
            s1.commit()

        # Reused connection with NO context must fail closed
        with Session(single_conn_engine) as s2:
            assert s2.exec(select(ExceptionCase)).all() == []

        # Reused connection with org_b context must see ONLY org_b
        with Session(single_conn_engine) as s3:
            set_tenant_context(s3, org_b)
            assert {c.id for c in s3.exec(select(ExceptionCase)).all()} == {rows_b["case_id"]}
            s3.commit()

        # Concurrent multi-tenant requests on shared pool
        app_engine, _ = pg_engines

        def _query_tenant(org_id: str) -> set[str]:
            with Session(app_engine) as sess:
                set_tenant_context(sess, org_id)
                return {c.org_id for c in sess.exec(select(ExceptionCase)).all()}

        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = [
                (
                    org_a if i % 2 == 0 else org_b,
                    pool.submit(_query_tenant, org_a if i % 2 == 0 else org_b),
                )
                for i in range(16)
            ]
            for expected_org, fut in futs:
                assert fut.result() == {expected_org}
    finally:
        single_conn_engine.dispose()
        tiny_pool.dispose()


def test_background_worker_and_hindsight_bank_isolation(pg_engines):
    app_engine, mig_engine = pg_engines
    org_a = _uid("org-bg-a")
    org_b = _uid("org-bg-b")
    with Session(mig_engine) as s:
        s.add(Organization(id=org_a, name="BG A", slug=org_a))
        s.add(Organization(id=org_b, name="BG B", slug=org_b))
        s.commit()

    rows_a = _seed_tenant_rows(app_engine, org_a, _uid("BGA"))
    rows_b = _seed_tenant_rows(app_engine, org_b, _uid("BGB"))

    with Session(app_engine) as s:
        set_tenant_context(s, org_a)
        bank_a = get_tenant_bank_id(s, org_a)
        s.commit()
    with Session(app_engine) as s:
        set_tenant_context(s, org_b)
        bank_b = get_tenant_bank_id(s, org_b)
        s.commit()

    assert bank_a != bank_b
    assert org_a in bank_a
    assert org_b in bank_b

    op_id = _uid("OP")
    dec_id = _uid("DEC")
    with Session(app_engine) as s:
        set_tenant_context(s, org_a)
        s.add(
            Decision(
                id=dec_id,
                org_id=org_a,
                case_id=rows_a["case_id"],
                reviewer_id="priya",
                policy_version="v1.0",
                action="approve_with_adjustment",
                reason="Tenant A isolated decision",
                idempotency_key=f"idem-{dec_id}",
            )
        )
        s.flush()
        s.add(
            MemoryOperation(
                id=op_id,
                org_id=org_a,
                case_id=rows_a["case_id"],
                decision_id=dec_id,
                bank_id=bank_a,
                status="pending",
                document_id=f"doc-{dec_id}",
            )
        )
        s.commit()

    # Background worker runs with org_id context
    with Session(app_engine) as worker_sess:
        set_tenant_context(worker_sess, org_a)
        op = worker_sess.get(MemoryOperation, op_id)
        assert op is not None
        process_single_operation(worker_sess, HindsightAdapter(get_settings()), op)
        # Ensure org_b cases are never visible in worker_sess
        assert worker_sess.get(ExceptionCase, rows_b["case_id"]) is None


def test_full_auth_rbac_mfa_rotation_and_revocation_flows(pg_client: TestClient, pg_engines):
    app_engine, _ = pg_engines

    # 1. Unauthorized API access returns 401
    assert pg_client.get("/api/v1/exceptions").status_code == 401
    assert pg_client.get("/api/v1/orgs/members").status_code == 401
    assert pg_client.get("/api/v1/memory/operations").status_code == 401
    assert pg_client.get("/api/v1/evaluation/runs").status_code == 401

    # 2. Onboard Org A as FINANCE_ADMIN
    slug_a = _uid("acme")
    email_a = f"admin-{slug_a}@example.com"
    reg_a = _create_org_via_api(pg_client, slug_a, email_a)
    org_a_id = reg_a["organization"]["id"]
    verify_tok = reg_a.get("dev_email_verification_token")
    assert verify_tok

    # Verify email
    csrf = pg_client.cookies.get(CSRF_COOKIE_NAME)
    v_resp = pg_client.post("/api/v1/auth/verify-email", json={"token": verify_tok})
    assert v_resp.status_code == 200
    assert v_resp.json()["verified"] is True

    # Invalid verify token -> 400
    assert (
        pg_client.post("/api/v1/auth/verify-email", json={"token": "invalid-tok"}).status_code
        == 400
    )

    # 3. Privileged role (FINANCE_ADMIN) requires MFA for privileged actions until enabled
    inv_resp = pg_client.post(
        "/api/v1/orgs/invitations",
        json={"email": f"analyst-{slug_a}@example.com", "role": "AP_ANALYST"},
        headers={"X-CSRF-Token": csrf},
    )
    assert inv_resp.status_code == 403
    assert "Multi-factor authentication" in inv_resp.json()["error"]["message"]

    # 4. MFA Setup + Enable + Recovery code check
    setup_resp = pg_client.post("/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": csrf})
    assert setup_resp.status_code == 200
    secret = setup_resp.json()["secret"]
    recovery_codes = setup_resp.json()["recovery_codes"]
    assert len(recovery_codes) == 8

    totp_code = pyotp.TOTP(secret).now()
    enable_resp = pg_client.post(
        "/api/v1/auth/mfa/enable",
        json={"code": totp_code},
        headers={"X-CSRF-Token": csrf},
    )
    assert enable_resp.status_code == 200
    assert enable_resp.json()["mfa_enabled"] is True
    csrf = pg_client.cookies.get(CSRF_COOKIE_NAME)

    # Now privileged admin can invite AP_ANALYST
    analyst_email = f"analyst-{slug_a}@example.com"
    inv_ok = pg_client.post(
        "/api/v1/orgs/invitations",
        json={"email": analyst_email, "role": "AP_ANALYST"},
        headers={"X-CSRF-Token": csrf},
    )
    assert inv_ok.status_code == 201, inv_ok.text
    invite_token = inv_ok.json()["dev_invite_token"]

    # 5. Seed exception in Org A and Org B, verify API tenant isolation
    slug_b = _uid("beta")
    email_b = f"admin-{slug_b}@example.com"
    with TestClient(app) as client_b:
        reg_b = _create_org_via_api(client_b, slug_b, email_b)
        org_b_id = reg_b["organization"]["id"]
    rows_a = _seed_tenant_rows(app_engine, org_a_id, _uid("APIA"))
    rows_b = _seed_tenant_rows(app_engine, org_b_id, _uid("APIB"))

    exc_list = pg_client.get("/api/v1/exceptions")
    assert exc_list.status_code == 200
    exc_ids = {item["id"] for item in exc_list.json()["items"]}
    assert rows_a["case_id"] in exc_ids
    assert rows_b["case_id"] not in exc_ids
    assert pg_client.get(f"/api/v1/exceptions/{rows_b['case_id']}").status_code == 404

    # 6. Refresh-token rotation + reuse detection
    old_refresh = pg_client.cookies.get("ll_refresh_token")
    csrf = pg_client.cookies.get(CSRF_COOKIE_NAME)
    ref1 = pg_client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert ref1.status_code == 200
    csrf = pg_client.cookies.get(CSRF_COOKIE_NAME)
    new_refresh = pg_client.cookies.get("ll_refresh_token")
    assert new_refresh and new_refresh != old_refresh

    # Replay old refresh token -> reuse detected -> 401 and family revoked!
    pg_client.cookies.set("ll_refresh_token", old_refresh)
    replay_resp = pg_client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert replay_resp.status_code == 401
    assert pg_client.get("/api/v1/auth/me").status_code == 401

    # 7. Login as Admin A -> MFA required -> verify with recovery code
    pg_client.cookies.clear()
    login_a = pg_client.post(
        "/api/v1/auth/login", json={"email": email_a, "password": "StrongPass123!"}
    )
    assert login_a.status_code == 200
    assert login_a.json()["user"]["mfa_required_for_action"] is True
    csrf_a = pg_client.cookies.get(CSRF_COOKIE_NAME)

    # Without MFA verification, privileged org action is blocked
    assert (
        pg_client.post(
            "/api/v1/orgs/invitations",
            json={"email": "blocked@example.com", "role": "AUDITOR"},
            headers={"X-CSRF-Token": csrf_a},
        ).status_code
        == 403
    )

    rec_resp = pg_client.post(
        "/api/v1/auth/mfa/recover",
        json={"code": recovery_codes[0]},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert rec_resp.status_code == 200
    assert rec_resp.json()["remaining_recovery_codes"] == 7
    csrf_a = pg_client.cookies.get(CSRF_COOKIE_NAME)

    # 8. Accept invitation as AP_ANALYST in a fresh client
    with TestClient(app) as analyst_client:
        acc_resp = analyst_client.post(
            "/api/v1/orgs/invitations/accept",
            json={
                "token": invite_token,
                "full_name": "Analyst One",
                "password": "AnalystPass123!",
            },
        )
        assert acc_resp.status_code == 200, acc_resp.text
        login_analyst = analyst_client.post(
            "/api/v1/auth/login",
            json={"email": analyst_email, "password": "AnalystPass123!"},
        )
        assert login_analyst.status_code == 200
        analyst_csrf = analyst_client.cookies.get(CSRF_COOKIE_NAME)

        # Role escalation attempt: AP_ANALYST cannot invite or change roles
        assert (
            analyst_client.post(
                "/api/v1/orgs/invitations",
                json={"email": "escalate@example.com", "role": "FINANCE_ADMIN"},
                headers={"X-CSRF-Token": analyst_csrf},
            ).status_code
            == 403
        )

        # Admin A suspends Analyst -> Analyst's session is revoked immediately!
        members_resp = pg_client.get("/api/v1/orgs/members")
        assert members_resp.status_code == 200
        analyst_mem = next(m for m in members_resp.json()["members"] if m["email"] == analyst_email)
        patch_resp = pg_client.patch(
            f"/api/v1/orgs/members/{analyst_mem['id']}",
            json={"status": "revoked"},
            headers={"X-CSRF-Token": csrf_a},
        )
        assert patch_resp.status_code == 200
        assert analyst_client.get("/api/v1/auth/me").status_code == 401

    # 9. Organization switching: invite Admin A to Org B, switch org
    with TestClient(app) as admin_b_client:
        login_b = admin_b_client.post(
            "/api/v1/auth/login", json={"email": email_b, "password": "StrongPass123!"}
        )
        assert login_b.status_code == 200
        # Admin B sets up MFA so Admin B can invite Admin A to Org B
        csrf_b = admin_b_client.cookies.get(CSRF_COOKIE_NAME)
        sec_b = admin_b_client.post(
            "/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": csrf_b}
        ).json()["secret"]
        admin_b_client.post(
            "/api/v1/auth/mfa/enable",
            json={"code": pyotp.TOTP(sec_b).now()},
            headers={"X-CSRF-Token": csrf_b},
        )
        csrf_b = admin_b_client.cookies.get(CSRF_COOKIE_NAME)
        inv_ab = admin_b_client.post(
            "/api/v1/orgs/invitations",
            json={"email": email_a, "role": "AUDITOR"},
            headers={"X-CSRF-Token": csrf_b},
        )
        assert inv_ab.status_code == 201
        tok_ab = inv_ab.json()["dev_invite_token"]

    # Admin A accepts invite to Org B (note: user already exists, accept adds membership)
    pg_client.post(
        "/api/v1/orgs/invitations/accept",
        json={"token": tok_ab, "full_name": f"Admin {slug_a}", "password": "StrongPass123!"},
    )
    # Re-login as Admin A with MFA, then switch to Org B
    pg_client.cookies.clear()
    pg_client.post("/api/v1/auth/login", json={"email": email_a, "password": "StrongPass123!"})
    csrf_a = pg_client.cookies.get(CSRF_COOKIE_NAME)
    pg_client.post(
        "/api/v1/auth/mfa/verify",
        json={"code": pyotp.TOTP(secret).now()},
        headers={"X-CSRF-Token": csrf_a},
    )
    csrf_a = pg_client.cookies.get(CSRF_COOKIE_NAME)
    sw = pg_client.post(
        "/api/v1/auth/switch-org", json={"org_id": org_b_id}, headers={"X-CSRF-Token": csrf_a}
    )
    assert sw.status_code == 200
    assert sw.json()["organization"]["id"] == org_b_id
    sw_exc = pg_client.get("/api/v1/exceptions").json()
    assert {item["id"] for item in sw_exc["items"]} == {rows_b["case_id"]}

    # 10. Password recovery revokes active sessions
    reset_req = pg_client.post("/api/v1/auth/password-reset/request", json={"email": email_a})
    assert reset_req.status_code == 200
    reset_tok = reset_req.json()["dev_reset_token"]
    reset_conf = pg_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": reset_tok, "new_password": "NewStrongPassword999!"},
    )
    assert reset_conf.status_code == 200
    assert pg_client.get("/api/v1/auth/me").status_code == 401

    # Login with new password + logout + logout-all
    pg_client.cookies.clear()
    relogin = pg_client.post(
        "/api/v1/auth/login", json={"email": email_a, "password": "NewStrongPassword999!"}
    )
    assert relogin.status_code == 200
    csrf_new = pg_client.cookies.get(CSRF_COOKIE_NAME)
    assert (
        pg_client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_new}).status_code == 200
    )
    assert pg_client.get("/api/v1/auth/me").status_code == 401


def test_production_suppresses_dev_tokens(pg_client: TestClient, monkeypatch):
    from cryptography.fernet import Fernet

    from app.core.config import Settings, get_settings

    prod_settings = Settings(
        app_env="production",
        database_url=POSTGRES_APP_URL,
        jwt_secret_key="prod-test-secret-key-at-least-32-bytes-long",
        mfa_encryption_key=Fernet.generate_key().decode(),
        cookie_secure=False,
    )
    app.dependency_overrides[get_settings] = lambda: prod_settings
    monkeypatch.setattr("app.core.config.get_settings", lambda: prod_settings)
    try:
        slug = _uid("prod")
        email = f"prod-{slug}@example.com"
        reg = _create_org_via_api(pg_client, slug, email)
        assert "dev_email_verification_token" not in reg

        csrf = pg_client.cookies.get(CSRF_COOKIE_NAME)
        sec = pg_client.post("/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": csrf}).json()[
            "secret"
        ]
        pg_client.post(
            "/api/v1/auth/mfa/enable",
            json={"code": pyotp.TOTP(sec).now()},
            headers={"X-CSRF-Token": csrf},
        )
        csrf = pg_client.cookies.get(CSRF_COOKIE_NAME)
        inv = pg_client.post(
            "/api/v1/orgs/invitations",
            json={"email": f"inv-{slug}@example.com", "role": "AP_ANALYST"},
            headers={"X-CSRF-Token": csrf},
        )
        assert inv.status_code == 201
        assert "dev_invite_token" not in inv.json()

        reset_req = pg_client.post("/api/v1/auth/password-reset/request", json={"email": email})
        assert reset_req.status_code == 200
        assert "dev_reset_token" not in reset_req.json()
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_live_hindsight_two_bank_tenant_isolation(pg_engines, monkeypatch):
    settings = get_settings()
    if not (settings.hindsight_base_url and settings.hindsight_api_key):
        pytest.skip("HINDSIGHT_BASE_URL / HINDSIGHT_API_KEY not configured")

    import time

    monkeypatch.setattr("app.main.init_db", lambda *a, **kw: None)
    monkeypatch.setattr("app.main.seed_demo_data", lambda *a, **kw: None)

    app_engine, _ = pg_engines
    adapter = HindsightAdapter(settings)
    marker_a = f"ALPHAZEBRA-{uuid.uuid4().hex[:8].upper()}"
    marker_b = f"OMEGAQUARTZ-{uuid.uuid4().hex[:8].upper()}"

    with TestClient(app) as client_a, TestClient(app) as client_b:

        def _override():
            with Session(app_engine) as s:
                yield s

        app.dependency_overrides[get_session] = _override
        try:
            reg_a = _create_org_via_api(client_a, _uid("hsa"), f"hsa-{uuid.uuid4().hex[:6]}@ex.com")
            reg_b = _create_org_via_api(client_b, _uid("hsb"), f"hsb-{uuid.uuid4().hex[:6]}@ex.com")
            org_a = reg_a["organization"]["id"]
            org_b = reg_b["organization"]["id"]

            with Session(app_engine) as s:
                set_tenant_context(s, org_a)
                bank_a = get_tenant_bank_id(s, org_a)
                s.commit()
            with Session(app_engine) as s:
                set_tenant_context(s, org_b)
                bank_b = get_tenant_bank_id(s, org_b)
                s.commit()

            assert bank_a != bank_b

            adapter.bootstrap_bank(bank_a)
            adapter.bootstrap_bank(bank_b)

            res_a = adapter.retain_resolution(
                bank_id=bank_a,
                document_id=f"iso-a-{uuid.uuid4().hex[:6]}",
                content=f"Tenant A exclusive precedent {marker_a} approved freight surcharge.",
                tags=[f"org:{org_a}", "vendor:VND-ISO-A"],
                metadata={"org_id": org_a, "vendor_id": "VND-ISO-A"},
                retain_async=False,
            )
            res_b = adapter.retain_resolution(
                bank_id=bank_b,
                document_id=f"iso-b-{uuid.uuid4().hex[:6]}",
                content=f"Tenant B exclusive precedent {marker_b} rejected duplicate fee.",
                tags=[f"org:{org_b}", "vendor:VND-ISO-B"],
                metadata={"org_id": org_b, "vendor_id": "VND-ISO-B"},
                retain_async=False,
            )
            assert res_a.status in {"synchronized", "accepted", "queued", "completed"}
            assert res_b.status in {"synchronized", "accepted", "queued", "completed"}

            # Allow brief indexing window then query via authenticated /api/v1/memory/search
            time.sleep(3.0)
            search_a_own = client_a.get(f"/api/v1/memory/search?query={marker_a}")
            assert search_a_own.status_code == 200
            texts_a_own = " ".join(
                str(item) for item in search_a_own.json().get("hindsight_results", [])
            )
            assert marker_a in texts_a_own

            search_a_for_b = client_a.get(f"/api/v1/memory/search?query={marker_b}")
            assert search_a_for_b.status_code == 200
            texts_a_for_b = " ".join(
                str(item) for item in search_a_for_b.json().get("hindsight_results", [])
            )
            assert marker_b not in texts_a_for_b

            search_b_own = client_b.get(f"/api/v1/memory/search?query={marker_b}")
            assert search_b_own.status_code == 200
            texts_b_own = " ".join(
                str(item) for item in search_b_own.json().get("hindsight_results", [])
            )
            assert marker_b in texts_b_own

            search_b_for_a = client_b.get(f"/api/v1/memory/search?query={marker_a}")
            assert search_b_for_a.status_code == 200
            texts_b_for_a = " ".join(
                str(item) for item in search_b_for_a.json().get("hindsight_results", [])
            )
            assert marker_a not in texts_b_for_a
        finally:
            app.dependency_overrides.clear()


def test_erp_a_step0_edge_cases(pg_client: TestClient, pg_engines):
    """Step 0 check: expired/reused invite, CSRF rejection, unauthorized org switch."""
    from datetime import UTC, datetime, timedelta

    from app.models.entities import Invitation

    _, mig_engine = pg_engines
    slug_a = _uid("s0a")
    email_a = f"s0a-{slug_a}@example.com"
    reg_a = _create_org_via_api(pg_client, slug_a, email_a)
    org_a_id = reg_a["organization"]["id"]
    csrf_a = pg_client.cookies.get(CSRF_COOKIE_NAME)

    # Enable MFA for Admin A
    sec_a = pg_client.post("/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": csrf_a}).json()[
        "secret"
    ]
    pg_client.post(
        "/api/v1/auth/mfa/enable",
        json={"code": pyotp.TOTP(sec_a).now()},
        headers={"X-CSRF-Token": csrf_a},
    )
    csrf_a = pg_client.cookies.get(CSRF_COOKIE_NAME)

    # 1. CSRF missing, invalid, mismatched rejection (403)
    assert (
        pg_client.post(
            "/api/v1/orgs/invitations",
            json={"email": "x@example.com", "role": "AP_ANALYST"},
        ).status_code
        == 403
    )
    assert (
        pg_client.post(
            "/api/v1/orgs/invitations",
            json={"email": "x@example.com", "role": "AP_ANALYST"},
            headers={"X-CSRF-Token": "wrong-csrf-token"},
        ).status_code
        == 403
    )

    # 2. Cross-tenant organization switch restriction (403)
    with TestClient(app) as client_b:
        reg_b = _create_org_via_api(client_b, _uid("s0b"), f"s0b-{_uid('u')}@example.com")
        org_b_id = reg_b["organization"]["id"]
    sw_unauth = pg_client.post(
        "/api/v1/auth/switch-org",
        json={"org_id": org_b_id},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert sw_unauth.status_code == 403

    # 3. Reused invitation rejection & expired invitation rejection
    inv = pg_client.post(
        "/api/v1/orgs/invitations",
        json={"email": f"inv-{slug_a}@example.com", "role": "AP_ANALYST"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert inv.status_code == 201
    inv_tok = inv.json()["dev_invite_token"]
    inv_id = inv.json()["id"]

    with TestClient(app) as invitee:
        acc1 = invitee.post(
            "/api/v1/orgs/invitations/accept",
            json={"token": inv_tok, "full_name": "Invitee One", "password": "StrongPass123!"},
        )
        assert acc1.status_code == 200
        # Reused invitation must be rejected
        acc2 = invitee.post(
            "/api/v1/orgs/invitations/accept",
            json={"token": inv_tok, "full_name": "Invitee One", "password": "StrongPass123!"},
        )
        assert acc2.status_code in (400, 404, 410)

    # Expired invitation rejection
    inv_exp = pg_client.post(
        "/api/v1/orgs/invitations",
        json={"email": f"exp-{slug_a}@example.com", "role": "AP_ANALYST"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert inv_exp.status_code == 201
    exp_tok = inv_exp.json()["dev_invite_token"]
    exp_id = inv_exp.json()["id"]
    with Session(mig_engine) as s:
        row = s.get(Invitation, exp_id)
        assert row is not None and row.org_id == org_a_id and inv_id
        row.expires_at = datetime.now(UTC) - timedelta(hours=1)
        s.add(row)
        s.commit()

    with TestClient(app) as exp_client:
        acc_exp = exp_client.post(
            "/api/v1/orgs/invitations/accept",
            json={"token": exp_tok, "full_name": "Expired User", "password": "StrongPass123!"},
        )
        assert acc_exp.status_code in (400, 410)
