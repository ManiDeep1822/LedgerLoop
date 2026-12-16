import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from fastapi import Request
from sqlalchemy import text
from sqlmodel import Session

from app.core.config import Settings

_password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)

PRIVILEGED_ROLES = frozenset({"CONTROLLER", "FINANCE_ADMIN"})
ALL_ROLES = frozenset({"AP_ANALYST", "AP_LEAD", "CONTROLLER", "FINANCE_ADMIN", "AUDITOR"})


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def _build_multi_fernet(settings: Settings) -> MultiFernet:
    keys = [Fernet(settings.mfa_encryption_key.encode("utf-8"))]
    for prev in settings.previous_mfa_key_list:
        keys.append(Fernet(prev.encode("utf-8")))
    return MultiFernet(keys)


def encrypt_mfa_secret(secret: str, settings: Settings) -> str:
    fernet = Fernet(settings.mfa_encryption_key.encode("utf-8"))
    return fernet.encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_mfa_secret(token: str, settings: Settings) -> str:
    mf = _build_multi_fernet(settings)
    return mf.decrypt(token.encode("utf-8")).decode("utf-8")


def rotate_mfa_ciphertext(token: str, settings: Settings) -> str:
    """Re-encrypt an MFA ciphertext under the current primary key."""
    mf = _build_multi_fernet(settings)
    try:
        return mf.rotate(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to rotate MFA ciphertext with configured keys.") from exc


def generate_mfa_secret() -> str:
    return pyotp.random_base32()


def verify_totp_code(secret: str, code: str) -> bool:
    totp = pyotp.TOTP(secret)
    return bool(totp.verify(code.strip(), valid_window=1))


def generate_recovery_codes(count: int = 8) -> tuple[list[str], list[str]]:
    plain = [f"{secrets.token_hex(3).upper()}-{secrets.token_hex(3).upper()}" for _ in range(count)]
    hashed = [hash_token(c) for c in plain]
    return plain, hashed


def create_access_token(
    *,
    settings: Settings,
    user_id: str,
    org_id: str,
    role: str,
    family_id: str,
    mfa_verified: bool,
) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "org_id": org_id,
        "role": role,
        "family_id": family_id,
        "mfa_verified": mfa_verified,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_access_minutes)).timestamp()),
        "jti": secrets.token_hex(12),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm="HS256")


def decode_access_token(token: str, settings: Settings) -> dict:
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=["HS256"],
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
        options={"require": ["exp", "sub", "org_id", "role", "family_id", "iss", "aud"]},
    )


class SlidingWindowRateLimiter:
    """PostgreSQL-backed distributed rate limiter with in-memory fallback for SQLite/unit tests."""

    def __init__(self, max_requests: int = 20, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check_and_record(
        self,
        key: str,
        session: Session | None = None,
        *,
        max_requests: int | None = None,
        window_seconds: int | None = None,
        enabled: bool = True,
    ) -> bool:
        if not enabled:
            return True
        limit = max_requests or self.max_requests
        window = window_seconds or self.window_seconds

        if session is not None:
            bind = session.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                now_dt = datetime.now(UTC)
                with bind.begin() as conn:
                    row = conn.execute(
                        text(
                            """
                            INSERT INTO rate_limit_buckets (
                                bucket_key, window_started_at, request_count, updated_at
                            )
                            VALUES (:k, :now_dt, 1, :now_dt)
                            ON CONFLICT (bucket_key) DO UPDATE SET
                                request_count = CASE
                                    WHEN EXTRACT(
                                        EPOCH FROM (:now_dt - rate_limit_buckets.window_started_at)
                                    ) >= :win
                                    THEN 1
                                    ELSE rate_limit_buckets.request_count + 1
                                END,
                                window_started_at = CASE
                                    WHEN EXTRACT(
                                        EPOCH FROM (:now_dt - rate_limit_buckets.window_started_at)
                                    ) >= :win
                                    THEN :now_dt
                                    ELSE rate_limit_buckets.window_started_at
                                END,
                                updated_at = :now_dt
                            RETURNING request_count
                            """
                        ),
                        {"k": key, "now_dt": now_dt, "win": window},
                    ).first()
                    if row is not None:
                        return int(row[0]) <= limit

        now = time.monotonic()
        cutoff = now - window
        bucket = self._buckets[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True

    def reset(self, session: Session | None = None) -> None:
        self._buckets.clear()
        if session is not None:
            bind = session.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                with bind.begin() as conn:
                    conn.execute(text("DELETE FROM rate_limit_buckets"))


def get_client_ip(request: Request | None) -> str:
    if request is None:
        return "unknown"
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


auth_rate_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)
api_rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)
