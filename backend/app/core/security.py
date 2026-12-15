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
from cryptography.fernet import Fernet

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


def encrypt_mfa_secret(secret: str, settings: Settings) -> str:
    fernet = Fernet(settings.mfa_encryption_key.encode("utf-8"))
    return fernet.encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_mfa_secret(token: str, settings: Settings) -> str:
    fernet = Fernet(settings.mfa_encryption_key.encode("utf-8"))
    return fernet.decrypt(token.encode("utf-8")).decode("utf-8")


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
    """Bounded in-memory sliding-window rate limiter for auth/recovery endpoints."""

    def __init__(self, max_requests: int = 10, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check_and_record(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._buckets[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(now)
        return True

    def reset(self) -> None:
        self._buckets.clear()


auth_rate_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)
