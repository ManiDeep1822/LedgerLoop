from __future__ import annotations

import os
import uuid

import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.config import Settings, get_settings, validate_production_settings
from app.core.database import create_db_engine, get_session
from app.core.logging import redact_secrets
from app.core.security import (
    SlidingWindowRateLimiter,
    decrypt_mfa_secret,
    encrypt_mfa_secret,
    rotate_mfa_ciphertext,
)
from app.core.tenant import set_tenant_context
from app.integrations.email import send_transactional_email
from app.main import create_app
from app.models.entities import EmailDelivery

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


def test_production_config_fails_closed() -> None:
    valid_fernet = Fernet.generate_key().decode()
    bad = Settings(
        app_env="production",
        database_url="sqlite:///./bad.db",
        jwt_secret_key="too-short",
        mfa_encryption_key=valid_fernet,
        cookie_secure=False,
        demo_reset_enabled=True,
        cors_origins="*",
        trusted_hosts="*",
    )
    with pytest.raises(RuntimeError, match="Invalid production configuration"):
        validate_production_settings(bad)

    good = Settings(
        app_env="production",
        database_url="postgresql+psycopg://app:pass@postgres:5432/ledgerloop_erp",
        jwt_secret_key="x" * 48,
        mfa_encryption_key=valid_fernet,
        cookie_secure=True,
        demo_reset_enabled=False,
        cors_origins="https://erp.example.com",
        trusted_hosts="erp.example.com",
    )
    validate_production_settings(good)

    dev_fallback = Settings(
        app_env="production",
        database_url="postgresql+psycopg://app:pass@postgres:5432/ledgerloop_erp",
        jwt_secret_key="dev-local-jwt-secret-key-at-least-48-chars-long-0001",
        mfa_encryption_key="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        cookie_secure=True,
        demo_reset_enabled=False,
        cors_origins="https://erp.example.com",
        trusted_hosts="erp.example.com",
    )
    with pytest.raises(RuntimeError, match="Development fallback"):
        validate_production_settings(dev_fallback)


def test_mfa_key_rotation_and_secret_redaction() -> None:
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()

    old_settings = Settings(mfa_encryption_key=old_key)
    ciphertext = encrypt_mfa_secret("JBSWY3DPEHPK3PXP", old_settings)

    rotated_settings = Settings(
        mfa_encryption_key=new_key,
        previous_mfa_encryption_keys=old_key,
    )
    assert decrypt_mfa_secret(ciphertext, rotated_settings) == "JBSWY3DPEHPK3PXP"

    new_ciphertext = rotate_mfa_ciphertext(ciphertext, rotated_settings)
    new_only_settings = Settings(mfa_encryption_key=new_key)
    assert decrypt_mfa_secret(new_ciphertext, new_only_settings) == "JBSWY3DPEHPK3PXP"

    raw = (
        "Authorization: Bearer abc123def456 gsk_1234567890abcdef "
        "re_1234567890abcdef postgresql+psycopg://u:supersecret@db:5432/erp"
    )
    redacted = redact_secrets(raw)
    assert "abc123def456" not in redacted
    assert "gsk_1234567890abcdef" not in redacted
    assert "re_1234567890abcdef" not in redacted
    assert "supersecret" not in redacted


@pytest.mark.skipif(not _postgres_available(), reason="PostgreSQL 16 not reachable")
def test_erp_h_distributed_rate_limit_email_observability_and_integrity() -> None:
    engine = create_db_engine(POSTGRES_APP_URL)

    def _override_session():
        with Session(engine) as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_session] = _override_session
    client = TestClient(app)

    # 1. Distributed rate limiter across two independent worker instances sharing PostgreSQL
    bucket_key = f"test-multiworker:{uuid.uuid4().hex[:8]}"
    worker1 = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    worker2 = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    with Session(engine) as s:
        assert worker1.check_and_record(bucket_key, session=s) is True
        assert worker2.check_and_record(bucket_key, session=s) is True
        assert worker1.check_and_record(bucket_key, session=s) is False

    # 2. Health & Prometheus metrics
    live = client.get("/api/v1/health/live")
    assert live.status_code == 200 and live.json()["status"] == "live"

    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200 and ready.json()["database"] == "up"

    metrics = client.get("/api/v1/metrics")
    assert metrics.status_code == 200
    assert "ledgerloop_up 1" in metrics.text
    assert "ledgerloop_rate_limit_buckets" in metrics.text

    # 3. Register org -> verify email delivery tracking (blocked_unconfigured when no Resend key)
    reg = client.post(
        "/api/v1/auth/register-org",
        json={
            "organization_name": f"ERPH Org {uuid.uuid4().hex[:5]}",
            "full_name": "ERPH Admin",
            "email": f"erph_{uuid.uuid4().hex[:8]}@example.com",
            "password": "StrongPassword!123",
        },
    )
    assert reg.status_code == 201
    org_id = reg.json()["organization"]["id"]
    csrf = client.cookies.get("ll_csrf_token")
    setup = client.post("/api/v1/auth/mfa/setup", headers={"X-CSRF-Token": csrf}).json()
    mfa_code = pyotp.TOTP(setup["secret"]).now()
    en = client.post(
        "/api/v1/auth/mfa/enable",
        headers={"X-CSRF-Token": csrf},
        json={"code": mfa_code},
    )
    assert en.status_code == 200

    with Session(engine) as s:
        set_tenant_context(s, org_id)
        deliveries = s.exec(
            select(EmailDelivery).where(EmailDelivery.org_id == org_id)
        ).all()
        assert len(deliveries) >= 1
        settings = get_settings()
        if not settings.resend_api_key or settings.email_from.endswith(".local"):
            assert deliveries[0].status == "blocked_unconfigured"

        # Explicitly verify fail-closed unconfigured behavior with dummy settings
        unconfigured = Settings(resend_api_key="", email_from="noreply@ledgerloop.local")
        eml = send_transactional_email(
            s,
            settings=unconfigured,
            org_id=org_id,
            recipient_email="verify@example.com",
            template="test_alert",
            subject="Test",
            html_body="<p>Hi</p>",
            text_body="Hi",
        )
        assert eml.status == "blocked_unconfigured"
        s.commit()

    # 4. Financial Integrity Check endpoint
    integ = client.get("/api/v1/operations/integrity-check")
    assert integ.status_code == 200
    body = integ.json()
    assert body["all_passed"] is True
    assert body["checks"]["posted_journals_balanced"] is True
    assert body["checks"]["balance_sheet_equation_balanced"] is True
    assert body["checks"]["cash_flow_gl_reconciled"] is True
    assert body["checks"]["ap_subledger_matches_gl"] is True
    assert body["checks"]["ar_subledger_matches_gl"] is True

    app.dependency_overrides.clear()
    engine.dispose()
