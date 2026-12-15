from collections.abc import Generator
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Cookie, Depends, Header, Request
from sqlmodel import Session, select

from app.core.config import Settings, get_settings
from app.core.database import get_session
from app.core.errors import AppError
from app.core.security import PRIVILEGED_ROLES, constant_time_equals, decode_access_token
from app.core.tenant import set_tenant_context
from app.models.entities import Organization, OrganizationMembership, SessionFamily, User

ACCESS_COOKIE = "ll_access_token"
REFRESH_COOKIE = "ll_refresh_token"
CSRF_COOKIE = "ll_csrf_token"
WRITE_ROLES = ("AP_ANALYST", "AP_LEAD", "CONTROLLER", "FINANCE_ADMIN")


@dataclass(frozen=True)
class AuthContext:
    user_id: str
    email: str
    full_name: str
    org_id: str
    org_name: str
    role: str
    approval_limit_paise: int
    family_id: str
    mfa_verified: bool
    mfa_enabled: bool


def get_current_auth(
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    access_token: Annotated[str | None, Cookie(alias=ACCESS_COOKIE)] = None,
) -> AuthContext:
    if not access_token:
        raise AppError(401, "UNAUTHENTICATED", "Authentication required.")
    try:
        claims = decode_access_token(access_token, settings)
    except jwt.PyJWTError as exc:
        raise AppError(401, "INVALID_TOKEN", "Session expired or invalid.") from exc

    user_id = str(claims["sub"])
    org_id = str(claims["org_id"])
    token_role = str(claims["role"])
    family_id = str(claims["family_id"])
    mfa_verified = bool(claims.get("mfa_verified", False))

    family = session.get(SessionFamily, family_id)
    if family is None or family.revoked_at is not None or family.user_id != user_id:
        raise AppError(401, "SESSION_REVOKED", "Session has been revoked.")

    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise AppError(401, "USER_INACTIVE", "User account is inactive.")

    org = session.get(Organization, org_id)
    if org is None or org.status != "active":
        raise AppError(403, "ORG_INACTIVE", "Organization is inactive.")

    membership = session.exec(
        select(OrganizationMembership).where(
            OrganizationMembership.org_id == org_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == "active",
        )
    ).first()
    if membership is None or membership.role != token_role:
        raise AppError(
            401,
            "MEMBERSHIP_CHANGED",
            "Organization membership or role changed; please sign in again.",
        )

    return AuthContext(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        org_id=org.id,
        org_name=org.name,
        role=membership.role,
        approval_limit_paise=membership.approval_limit_paise,
        family_id=family.id,
        mfa_verified=mfa_verified,
        mfa_enabled=user.mfa_enabled,
    )


def require_csrf(
    request: Request,
    csrf_cookie: Annotated[str | None, Cookie(alias=CSRF_COOKIE)] = None,
    csrf_header: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    if not csrf_cookie or not csrf_header or not constant_time_equals(csrf_cookie, csrf_header):
        raise AppError(403, "CSRF_FAILED", "Missing or invalid CSRF token.")


def require_roles(*allowed_roles: str, enforce_mfa_for_privileged: bool = True):
    def _dep(auth: Annotated[AuthContext, Depends(get_current_auth)]) -> AuthContext:
        if allowed_roles and auth.role not in allowed_roles:
            raise AppError(403, "FORBIDDEN", "Insufficient permissions for this action.")
        if enforce_mfa_for_privileged and auth.role in PRIVILEGED_ROLES and not auth.mfa_verified:
            raise AppError(
                403,
                "MFA_REQUIRED",
                "Multi-factor authentication is required for privileged financial roles.",
            )
        return auth

    return _dep


def get_tenant_session(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_session)],
) -> Generator[Session, None, None]:
    """Establish transaction-scoped PostgreSQL RLS context for the authenticated tenant."""
    set_tenant_context(session, auth.org_id)
    yield session
