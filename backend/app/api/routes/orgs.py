import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.core.auth import AuthContext, get_current_auth, require_csrf, require_roles
from app.core.config import Settings, get_settings
from app.core.database import get_session
from app.core.errors import AppError
from app.core.security import ALL_ROLES, auth_rate_limiter, get_client_ip, hash_password, hash_token
from app.core.tenant import set_tenant_context
from app.integrations.email import send_transactional_email
from app.models.entities import (
    Invitation,
    OrganizationMembership,
    SessionFamily,
    User,
)

router = APIRouter(prefix="/orgs", tags=["organizations"])


class InviteMemberRequest(BaseModel):
    email: str = Field(min_length=5, max_length=200)
    role: str = Field(default="AP_ANALYST")
    approval_limit_paise: int = Field(default=5000000, ge=0)


class AcceptInviteRequest(BaseModel):
    token: str
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class UpdateMembershipRequest(BaseModel):
    role: str | None = None
    approval_limit_paise: int | None = Field(default=None, ge=0)
    status: str | None = None  # active | revoked


@router.get("/members")
def list_members(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_session)],
):
    memberships = session.exec(
        select(OrganizationMembership).where(OrganizationMembership.org_id == auth.org_id)
    ).all()
    user_ids = [m.user_id for m in memberships]
    users = {u.id: u for u in session.exec(select(User).where(User.id.in_(user_ids))).all()}
    invitations = session.exec(
        select(Invitation).where(
            Invitation.org_id == auth.org_id,
            Invitation.accepted_at.is_(None),
        )
    ).all()
    return {
        "members": [
            {
                "id": m.id,
                "user_id": m.user_id,
                "email": users[m.user_id].email if m.user_id in users else "",
                "full_name": users[m.user_id].full_name if m.user_id in users else "",
                "role": m.role,
                "approval_limit_paise": m.approval_limit_paise,
                "status": m.status,
            }
            for m in memberships
        ],
        "pending_invitations": [
            {
                "id": inv.id,
                "email": inv.email,
                "role": inv.role,
                "expires_at": inv.expires_at.isoformat(),
            }
            for inv in invitations
        ],
    }


@router.post("/invitations", status_code=201, dependencies=[Depends(require_csrf)])
def create_invitation(
    body: InviteMemberRequest,
    auth: Annotated[AuthContext, Depends(require_roles("FINANCE_ADMIN"))],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    if body.role not in ALL_ROLES:
        raise AppError(422, "INVALID_ROLE", f"Unsupported role '{body.role}'.")

    now = datetime.now(UTC)
    raw_token = secrets.token_urlsafe(32)
    inv = Invitation(
        id=f"inv-{uuid.uuid4().hex[:10]}",
        org_id=auth.org_id,
        email=body.email.strip().lower(),
        role=body.role,
        approval_limit_paise=body.approval_limit_paise,
        token_hash=hash_token(raw_token),
        invited_by_user_id=auth.user_id,
        expires_at=now + timedelta(days=7),
        created_at=now,
    )
    set_tenant_context(session, auth.org_id)
    send_transactional_email(
        session,
        settings=settings,
        org_id=auth.org_id,
        recipient_email=inv.email,
        template="org_invitation",
        subject="You have been invited to LedgerLoop",
        html_body=f"<p>You have been invited as {inv.role}.</p>",
        text_body=f"You have been invited as {inv.role}.",
    )
    session.add(inv)
    session.commit()
    out: dict = {"id": inv.id, "email": inv.email, "role": inv.role}
    if settings.app_env in {"development", "test"}:
        out["dev_invite_token"] = raw_token
    return out


@router.post("/invitations/accept")
def accept_invitation(
    body: AcceptInviteRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    client_ip = get_client_ip(request)
    if not auth_rate_limiter.check_and_record(
        f"invite_accept:{client_ip}", session=session, enabled=settings.rate_limit_enabled
    ):
        raise AppError(429, "RATE_LIMITED", "Too many invitation attempts. Please wait and retry.")
    inv = session.exec(
        select(Invitation).where(Invitation.token_hash == hash_token(body.token))
    ).first()
    now = datetime.now(UTC)
    exp = (
        inv.expires_at
        if (inv and inv.expires_at.tzinfo)
        else (inv.expires_at.replace(tzinfo=UTC) if inv else now)
    )
    if inv is None or inv.accepted_at is not None or exp < now:
        raise AppError(400, "INVALID_INVITATION", "Invitation token is invalid or expired.")

    user = session.exec(select(User).where(User.email == inv.email)).first()
    if user is None:
        user = User(
            id=f"usr-{uuid.uuid4().hex[:10]}",
            email=inv.email,
            full_name=body.full_name.strip(),
            password_hash=hash_password(body.password),
            email_verified_at=now,
            is_active=True,
            created_at=now,
        )
        session.add(user)
        session.flush()

    existing_mem = session.exec(
        select(OrganizationMembership).where(
            OrganizationMembership.org_id == inv.org_id,
            OrganizationMembership.user_id == user.id,
        )
    ).first()
    if existing_mem is None:
        mem = OrganizationMembership(
            id=f"mem-{uuid.uuid4().hex[:10]}",
            org_id=inv.org_id,
            user_id=user.id,
            role=inv.role,
            approval_limit_paise=inv.approval_limit_paise,
            status="active",
            created_at=now,
        )
        session.add(mem)
    else:
        existing_mem.role = inv.role
        existing_mem.approval_limit_paise = inv.approval_limit_paise
        existing_mem.status = "active"
        session.add(existing_mem)

    inv.accepted_at = now
    session.add(inv)
    session.commit()
    return {"accepted": True, "org_id": inv.org_id, "role": inv.role}


@router.patch("/members/{membership_id}", dependencies=[Depends(require_csrf)])
def update_membership(
    membership_id: str,
    body: UpdateMembershipRequest,
    auth: Annotated[AuthContext, Depends(require_roles("FINANCE_ADMIN"))],
    session: Annotated[Session, Depends(get_session)],
):
    mem = session.get(OrganizationMembership, membership_id)
    if mem is None or mem.org_id != auth.org_id:
        raise AppError(404, "MEMBERSHIP_NOT_FOUND", "Membership not found.")

    if body.role is not None:
        if body.role not in ALL_ROLES:
            raise AppError(422, "INVALID_ROLE", f"Unsupported role '{body.role}'.")
        mem.role = body.role
    if body.approval_limit_paise is not None:
        mem.approval_limit_paise = body.approval_limit_paise
    if body.status is not None:
        if body.status not in {"active", "revoked"}:
            raise AppError(422, "INVALID_STATUS", "Status must be 'active' or 'revoked'.")
        mem.status = body.status

    session.add(mem)

    # Invalidate affected sessions immediately when role changes or membership is revoked
    now = datetime.now(UTC)
    families = session.exec(
        select(SessionFamily).where(
            SessionFamily.user_id == mem.user_id,
            SessionFamily.org_id == mem.org_id,
            SessionFamily.revoked_at.is_(None),
        )
    ).all()
    for fam in families:
        fam.revoked_at = now
        session.add(fam)

    session.commit()
    return {
        "id": mem.id,
        "role": mem.role,
        "approval_limit_paise": mem.approval_limit_paise,
        "status": mem.status,
        "revoked_sessions": len(families),
    }
