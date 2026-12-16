import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.core.auth import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    REFRESH_COOKIE,
    AuthContext,
    get_current_auth,
    require_csrf,
)
from app.core.config import Settings, get_settings
from app.core.database import get_session
from app.core.errors import AppError
from app.core.security import (
    auth_rate_limiter,
    create_access_token,
    decrypt_mfa_secret,
    encrypt_mfa_secret,
    generate_mfa_secret,
    generate_recovery_codes,
    get_client_ip,
    hash_password,
    hash_token,
    verify_password,
    verify_totp_code,
)
from app.core.tenant import set_tenant_context
from app.integrations.email import send_transactional_email
from app.models.entities import (
    EmailVerificationToken,
    MemoryBankMapping,
    Organization,
    OrganizationMembership,
    PasswordResetToken,
    Policy,
    RefreshToken,
    SessionFamily,
    User,
    Vendor,
)
from app.services.accounting import seed_starter_coa
from app.services.approvals import seed_default_approval_workflow
from app.services.tax import seed_default_indian_tax_rules

router = APIRouter(prefix="/auth", tags=["auth"])


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _issue_session_cookies(
    *,
    response: Response,
    session: Session,
    settings: Settings,
    user: User,
    membership: OrganizationMembership,
    mfa_verified: bool,
    family: SessionFamily | None = None,
) -> tuple[SessionFamily, str]:
    now = datetime.now(UTC)
    if family is None:
        family = SessionFamily(
            id=f"SF-{uuid.uuid4().hex[:12].upper()}",
            user_id=user.id,
            org_id=membership.org_id,
            created_at=now,
        )
        session.add(family)
        session.flush()

    raw_refresh = secrets.token_urlsafe(48)
    rt = RefreshToken(
        id=f"RT-{uuid.uuid4().hex[:12].upper()}",
        family_id=family.id,
        token_hash=hash_token(raw_refresh),
        expires_at=now + timedelta(days=settings.refresh_token_days),
        created_at=now,
    )
    session.add(rt)

    access_jwt = create_access_token(
        settings=settings,
        user_id=user.id,
        org_id=membership.org_id,
        role=membership.role,
        family_id=family.id,
        mfa_verified=mfa_verified,
    )
    csrf_token = secrets.token_urlsafe(24)

    response.set_cookie(
        key=ACCESS_COOKIE,
        value=access_jwt,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.jwt_access_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=raw_refresh,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.refresh_token_days * 86400,
        path="/api/v1/auth",
    )
    response.set_cookie(
        key=CSRF_COOKIE,
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.refresh_token_days * 86400,
        path="/",
    )
    return family, csrf_token


def _clear_session_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")
    response.delete_cookie(CSRF_COOKIE, path="/")


class RegisterOrgRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=120)
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str
    password: str
    org_id: str | None = None


class SwitchOrgRequest(BaseModel):
    org_id: str


class VerifyEmailRequest(BaseModel):
    token: str


class PasswordResetRequestBody(BaseModel):
    email: str


class PasswordResetConfirmBody(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class MfaCodeBody(BaseModel):
    code: str


@router.post("/register-org", status_code=201)
def register_organization(
    body: RegisterOrgRequest,
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    client_ip = get_client_ip(request)
    if not auth_rate_limiter.check_and_record(
        f"register:{client_ip}",
        session=session,
        max_requests=100,
        enabled=settings.rate_limit_enabled,
    ):
        raise AppError(
            429, "RATE_LIMITED", "Too many registration attempts. Please wait and retry."
        )
    email = body.email.strip().lower()
    if session.exec(select(User).where(User.email == email)).first() is not None:
        raise AppError(409, "EMAIL_EXISTS", "An account with this email already exists.")

    now = datetime.now(UTC)
    org_id = f"org-{uuid.uuid4().hex[:10]}"
    slug = f"{body.organization_name.strip().lower().replace(' ', '-')[:30]}-{uuid.uuid4().hex[:4]}"
    org = Organization(
        id=org_id,
        name=body.organization_name.strip(),
        slug=slug,
        status="active",
        created_at=now,
    )
    user = User(
        id=f"usr-{uuid.uuid4().hex[:10]}",
        email=email,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        is_active=True,
        created_at=now,
    )
    membership = OrganizationMembership(
        id=f"mem-{uuid.uuid4().hex[:10]}",
        org_id=org.id,
        user_id=user.id,
        role="FINANCE_ADMIN",
        approval_limit_paise=100000000,
        status="active",
        created_at=now,
    )
    bank_map = MemoryBankMapping(
        id=f"mbm-{uuid.uuid4().hex[:10]}",
        org_id=org.id,
        bank_id=f"ledgerloop-prod-{org.id}",
        created_at=now,
    )
    default_policy = Policy(
        id=f"pol-{uuid.uuid4().hex[:10]}",
        org_id=org.id,
        version="POL-2026-Q4",
        effective_from=now,
        is_current=True,
    )
    raw_verify = secrets.token_urlsafe(32)
    verify_tok = EmailVerificationToken(
        id=f"evt-{uuid.uuid4().hex[:10]}",
        user_id=user.id,
        token_hash=hash_token(raw_verify),
        expires_at=now + timedelta(hours=24),
        created_at=now,
    )

    session.add(org)
    session.add(user)
    session.flush()
    set_tenant_context(session, org.id)
    session.add(membership)
    session.add(bank_map)
    default_vendor = Vendor(
        id=f"VND-{uuid.uuid4().hex[:8].upper()}",
        org_id=org.id,
        name="Default Supplier Pvt Ltd",
        registration_status="registered",
        written_terms="Net 30",
        active=True,
    )
    session.add(default_policy)
    session.add(default_vendor)
    session.add(verify_tok)
    seed_starter_coa(session, org.id, actor_user_id=user.id)
    seed_default_indian_tax_rules(session, org.id, actor_user_id=user.id)
    seed_default_approval_workflow(session, org.id, actor_user_id=user.id)

    _issue_session_cookies(
        response=response,
        session=session,
        settings=settings,
        user=user,
        membership=membership,
        mfa_verified=False,
    )
    send_transactional_email(
        session,
        settings=settings,
        org_id=org.id,
        recipient_email=user.email,
        template="verify_email",
        subject="Verify your LedgerLoop account",
        html_body="<p>Please verify your LedgerLoop email address.</p>",
        text_body="Please verify your LedgerLoop email address.",
    )
    session.commit()

    out: dict = {
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name},
        "organization": {"id": org.id, "name": org.name, "role": membership.role},
    }
    if settings.app_env in {"development", "test"}:
        out["dev_email_verification_token"] = raw_verify
    return out


@router.post("/login")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    client_ip = get_client_ip(request)
    email = body.email.strip().lower()
    if not auth_rate_limiter.check_and_record(
        f"login:{client_ip}:{email}", session=session, enabled=settings.rate_limit_enabled
    ):
        raise AppError(429, "RATE_LIMITED", "Too many login attempts. Please wait and retry.")

    user = session.exec(select(User).where(User.email == email)).first()
    if user is None or not user.is_active or not verify_password(user.password_hash, body.password):
        raise AppError(401, "INVALID_CREDENTIALS", "Invalid email or password.")

    memberships = session.exec(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == "active",
        )
    ).all()
    if not memberships:
        raise AppError(403, "NO_ACTIVE_ORG", "No active organization membership found.")

    selected = memberships[0]
    if body.org_id:
        match = [m for m in memberships if m.org_id == body.org_id]
        if not match:
            raise AppError(403, "FORBIDDEN_ORG", "Not a member of the requested organization.")
        selected = match[0]

    org = session.get(Organization, selected.org_id)
    _issue_session_cookies(
        response=response,
        session=session,
        settings=settings,
        user=user,
        membership=selected,
        mfa_verified=not user.mfa_enabled,
    )
    session.commit()
    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "mfa_enabled": user.mfa_enabled,
            "mfa_required_for_action": user.mfa_enabled,
        },
        "organization": {
            "id": selected.org_id,
            "name": org.name if org else selected.org_id,
            "role": selected.role,
        },
    }


@router.post("/refresh")
def refresh_session(
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
):
    if not refresh_token:
        raise AppError(401, "MISSING_REFRESH", "Refresh token required.")

    tok_hash = hash_token(refresh_token)
    rt = session.exec(select(RefreshToken).where(RefreshToken.token_hash == tok_hash)).first()
    if rt is None:
        _clear_session_cookies(response)
        raise AppError(401, "INVALID_REFRESH", "Invalid refresh token.")

    family = session.get(SessionFamily, rt.family_id)
    now = datetime.now(UTC)
    if (
        rt.used_at is not None
        or rt.revoked_at is not None
        or family is None
        or family.revoked_at is not None
    ):
        # Reuse detection: revoke entire session family immediately
        if family is not None and family.revoked_at is None:
            family.revoked_at = now
            session.add(family)
            session.commit()
        _clear_session_cookies(response)
        raise AppError(401, "REFRESH_REUSE_DETECTED", "Session revoked due to token reuse.")

    if _ensure_utc(rt.expires_at) < now:
        _clear_session_cookies(response)
        raise AppError(401, "REFRESH_EXPIRED", "Refresh token expired.")

    user = session.get(User, family.user_id)
    membership = session.exec(
        select(OrganizationMembership).where(
            OrganizationMembership.org_id == family.org_id,
            OrganizationMembership.user_id == family.user_id,
            OrganizationMembership.status == "active",
        )
    ).first()
    if user is None or not user.is_active or membership is None:
        family.revoked_at = now
        session.add(family)
        session.commit()
        _clear_session_cookies(response)
        raise AppError(401, "MEMBERSHIP_REVOKED", "Session no longer valid.")

    rt.used_at = now
    session.add(rt)
    _issue_session_cookies(
        response=response,
        session=session,
        settings=settings,
        user=user,
        membership=membership,
        mfa_verified=not user.mfa_enabled,
        family=family,
    )
    session.commit()
    return {"refreshed": True}


@router.post("/logout", dependencies=[Depends(require_csrf)])
def logout(
    response: Response,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_session)],
):
    family = session.get(SessionFamily, auth.family_id)
    if family and family.revoked_at is None:
        family.revoked_at = datetime.now(UTC)
        session.add(family)
        session.commit()
    _clear_session_cookies(response)
    return {"logged_out": True}


@router.post("/logout-all", dependencies=[Depends(require_csrf)])
def logout_all_sessions(
    response: Response,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_session)],
):
    now = datetime.now(UTC)
    families = session.exec(
        select(SessionFamily).where(
            SessionFamily.user_id == auth.user_id,
            SessionFamily.revoked_at.is_(None),
        )
    ).all()
    for fam in families:
        fam.revoked_at = now
        session.add(fam)
    session.commit()
    _clear_session_cookies(response)
    return {"revoked_sessions": len(families)}


@router.post("/switch-org", dependencies=[Depends(require_csrf)])
def switch_organization(
    body: SwitchOrgRequest,
    response: Response,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    membership = session.exec(
        select(OrganizationMembership).where(
            OrganizationMembership.org_id == body.org_id,
            OrganizationMembership.user_id == auth.user_id,
            OrganizationMembership.status == "active",
        )
    ).first()
    if membership is None:
        raise AppError(403, "FORBIDDEN_ORG", "Not an active member of this organization.")

    user = session.get(User, auth.user_id)
    org = session.get(Organization, body.org_id)
    if user is None or org is None or org.status != "active":
        raise AppError(403, "ORG_INACTIVE", "Target organization is unavailable.")

    # Revoke previous session family and create new family for switched org
    prev_family = session.get(SessionFamily, auth.family_id)
    if prev_family and prev_family.revoked_at is None:
        prev_family.revoked_at = datetime.now(UTC)
        session.add(prev_family)

    _issue_session_cookies(
        response=response,
        session=session,
        settings=settings,
        user=user,
        membership=membership,
        mfa_verified=auth.mfa_verified,
    )
    session.commit()
    return {
        "organization": {"id": org.id, "name": org.name, "role": membership.role},
    }


@router.get("/me")
def get_me(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_session)],
):
    memberships = session.exec(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == auth.user_id,
            OrganizationMembership.status == "active",
        )
    ).all()
    orgs = {
        o.id: o
        for o in session.exec(
            select(Organization).where(Organization.id.in_([m.org_id for m in memberships]))
        ).all()
    }
    return {
        "user": {
            "id": auth.user_id,
            "email": auth.email,
            "full_name": auth.full_name,
            "mfa_enabled": auth.mfa_enabled,
            "mfa_verified": auth.mfa_verified,
        },
        "active_organization": {
            "id": auth.org_id,
            "name": auth.org_name,
            "role": auth.role,
            "approval_limit_paise": auth.approval_limit_paise,
        },
        "memberships": [
            {
                "org_id": m.org_id,
                "org_name": orgs[m.org_id].name if m.org_id in orgs else m.org_id,
                "role": m.role,
            }
            for m in memberships
        ],
    }


@router.post("/verify-email")
def verify_email(
    body: VerifyEmailRequest,
    session: Annotated[Session, Depends(get_session)],
):
    tok = session.exec(
        select(EmailVerificationToken).where(
            EmailVerificationToken.token_hash == hash_token(body.token)
        )
    ).first()
    now = datetime.now(UTC)
    if tok is None or tok.used_at is not None or _ensure_utc(tok.expires_at) < now:
        raise AppError(400, "INVALID_TOKEN", "Verification token is invalid or expired.")
    user = session.get(User, tok.user_id)
    if user is None:
        raise AppError(404, "USER_NOT_FOUND", "User not found.")
    user.email_verified_at = now
    tok.used_at = now
    session.add(user)
    session.add(tok)
    session.commit()
    return {"verified": True}


@router.post("/password-reset/request")
def request_password_reset(
    body: PasswordResetRequestBody,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    client_ip = get_client_ip(request)
    email = body.email.strip().lower()
    if not auth_rate_limiter.check_and_record(
        f"pwreset:{client_ip}:{email}", session=session, enabled=settings.rate_limit_enabled
    ):
        raise AppError(429, "RATE_LIMITED", "Too many password reset requests.")

    user = session.exec(select(User).where(User.email == email)).first()
    raw_token: str | None = None
    if user is not None and user.is_active:
        now = datetime.now(UTC)
        raw_token = secrets.token_urlsafe(32)
        session.add(
            PasswordResetToken(
                id=f"prt-{uuid.uuid4().hex[:10]}",
                user_id=user.id,
                token_hash=hash_token(raw_token),
                expires_at=now + timedelta(hours=1),
                created_at=now,
            )
        )
        mem = session.exec(
            select(OrganizationMembership).where(OrganizationMembership.user_id == user.id)
        ).first()
        if mem is not None:
            set_tenant_context(session, mem.org_id)
            send_transactional_email(
                session,
                settings=settings,
                org_id=mem.org_id,
                recipient_email=user.email,
                template="password_reset",
                subject="LedgerLoop password reset request",
                html_body="<p>A password reset was requested for your account.</p>",
                text_body="A password reset was requested for your account.",
            )
        session.commit()

    resp: dict = {"accepted": True}
    if raw_token and settings.app_env in {"development", "test"}:
        resp["dev_reset_token"] = raw_token
    return resp


@router.post("/password-reset/confirm")
def confirm_password_reset(
    body: PasswordResetConfirmBody,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
):
    tok = session.exec(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(body.token))
    ).first()
    now = datetime.now(UTC)
    if tok is None or tok.used_at is not None or _ensure_utc(tok.expires_at) < now:
        raise AppError(400, "INVALID_TOKEN", "Password reset token is invalid or expired.")

    user = session.get(User, tok.user_id)
    if user is None:
        raise AppError(404, "USER_NOT_FOUND", "User not found.")

    user.password_hash = hash_password(body.new_password)
    tok.used_at = now
    session.add(user)
    session.add(tok)

    # Revoke all active sessions on password reset
    families = session.exec(
        select(SessionFamily).where(
            SessionFamily.user_id == user.id,
            SessionFamily.revoked_at.is_(None),
        )
    ).all()
    for fam in families:
        fam.revoked_at = now
        session.add(fam)

    session.commit()
    _clear_session_cookies(response)
    return {"password_reset": True}


@router.post("/mfa/setup", dependencies=[Depends(require_csrf)])
def setup_mfa(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    user = session.get(User, auth.user_id)
    if user is None:
        raise AppError(404, "USER_NOT_FOUND", "User not found.")
    secret = generate_mfa_secret()
    plain_codes, hashed_codes = generate_recovery_codes()
    user.mfa_secret_enc = encrypt_mfa_secret(secret, settings)
    user.mfa_recovery_codes_json = hashed_codes
    session.add(user)
    session.commit()
    return {
        "secret": secret,
        "provisioning_uri": f"otpauth://totp/LedgerLoop:{user.email}?secret={secret}&issuer=LedgerLoop",
        "recovery_codes": plain_codes,
    }


@router.post("/mfa/enable", dependencies=[Depends(require_csrf)])
def enable_mfa(
    body: MfaCodeBody,
    response: Response,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    user = session.get(User, auth.user_id)
    if user is None or not user.mfa_secret_enc:
        raise AppError(400, "MFA_NOT_INITIALIZED", "Run MFA setup before enabling.")
    secret = decrypt_mfa_secret(user.mfa_secret_enc, settings)
    if not verify_totp_code(secret, body.code):
        raise AppError(400, "INVALID_MFA_CODE", "Invalid TOTP code.")
    user.mfa_enabled = True
    session.add(user)

    membership = session.exec(
        select(OrganizationMembership).where(
            OrganizationMembership.org_id == auth.org_id,
            OrganizationMembership.user_id == auth.user_id,
            OrganizationMembership.status == "active",
        )
    ).first()
    family = session.get(SessionFamily, auth.family_id)
    if membership and family:
        _issue_session_cookies(
            response=response,
            session=session,
            settings=settings,
            user=user,
            membership=membership,
            mfa_verified=True,
            family=family,
        )
    session.commit()
    return {"mfa_enabled": True, "mfa_verified": True}


@router.post("/mfa/verify", dependencies=[Depends(require_csrf)])
def verify_mfa(
    body: MfaCodeBody,
    request: Request,
    response: Response,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    client_ip = get_client_ip(request)
    if not auth_rate_limiter.check_and_record(
        f"mfa:{client_ip}:{auth.user_id}", session=session, enabled=settings.rate_limit_enabled
    ):
        raise AppError(429, "RATE_LIMITED", "Too many MFA verification attempts.")

    user = session.get(User, auth.user_id)
    if user is None or not user.mfa_enabled or not user.mfa_secret_enc:
        raise AppError(400, "MFA_NOT_ENABLED", "MFA is not enabled on this account.")
    secret = decrypt_mfa_secret(user.mfa_secret_enc, settings)
    if not verify_totp_code(secret, body.code):
        raise AppError(401, "INVALID_MFA_CODE", "Invalid TOTP code.")

    membership = session.exec(
        select(OrganizationMembership).where(
            OrganizationMembership.org_id == auth.org_id,
            OrganizationMembership.user_id == auth.user_id,
            OrganizationMembership.status == "active",
        )
    ).first()
    family = session.get(SessionFamily, auth.family_id)
    if membership is None or family is None:
        raise AppError(401, "SESSION_INVALID", "Session invalid.")

    _issue_session_cookies(
        response=response,
        session=session,
        settings=settings,
        user=user,
        membership=membership,
        mfa_verified=True,
        family=family,
    )
    session.commit()
    return {"mfa_verified": True}


@router.post("/mfa/recover", dependencies=[Depends(require_csrf)])
def recover_mfa(
    body: MfaCodeBody,
    response: Response,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    user = session.get(User, auth.user_id)
    if user is None or not user.mfa_enabled:
        raise AppError(400, "MFA_NOT_ENABLED", "MFA is not enabled.")
    code_hash = hash_token(body.code.strip().upper())
    codes = list(user.mfa_recovery_codes_json or [])
    if code_hash not in codes:
        raise AppError(401, "INVALID_RECOVERY_CODE", "Invalid recovery code.")
    codes.remove(code_hash)
    user.mfa_recovery_codes_json = codes
    session.add(user)

    membership = session.exec(
        select(OrganizationMembership).where(
            OrganizationMembership.org_id == auth.org_id,
            OrganizationMembership.user_id == auth.user_id,
            OrganizationMembership.status == "active",
        )
    ).first()
    family = session.get(SessionFamily, auth.family_id)
    if membership and family:
        _issue_session_cookies(
            response=response,
            session=session,
            settings=settings,
            user=user,
            membership=membership,
            mfa_verified=True,
            family=family,
        )
    session.commit()
    return {"mfa_verified": True, "remaining_recovery_codes": len(codes)}
