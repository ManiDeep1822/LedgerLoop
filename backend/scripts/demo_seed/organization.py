from __future__ import annotations

import os
import secrets
import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.core.config import Settings
from app.core.security import encrypt_mfa_secret, generate_mfa_secret, hash_password
from app.core.tenant import set_tenant_context
from app.models.entities import (
    MemoryBankMapping,
    Organization,
    OrganizationMembership,
    Policy,
    User,
)

LOCATIONS = [
    ("HYD-HQ", "Hyderabad HQ (Telangana)", "36"),
    ("BLR-BR", "Bengaluru Branch (Karnataka)", "29"),
    ("VJA-BR", "Vijayawada Branch (Andhra Pradesh)", "37"),
    ("PNQ-BR", "Pune Branch (Maharashtra)", "27"),
]

TEAM_ROSTER = [
    ("ananya.rao@acme-demo.example.com", "Ananya Rao", "FINANCE_ADMIN", 10_000_000_00),
    ("vikram.menon@acme-demo.example.com", "Vikram Menon", "FINANCE_ADMIN", 10_000_000_00),
    ("priya.nair@acme-demo.example.com", "Priya Nair", "APPROVER", 2_500_000_00),
    ("rohan.kulkarni@acme-demo.example.com", "Rohan Kulkarni", "APPROVER", 1_500_000_00),
    ("meera.iyer@acme-demo.example.com", "Meera Iyer", "APPROVER", 1_000_000_00),
    ("karthik.reddy@acme-demo.example.com", "Karthik Reddy", "AP_CLERK", 100_000_00),
    ("sneha.patel@acme-demo.example.com", "Sneha Patel", "AP_CLERK", 100_000_00),
    ("arjun.desai@acme-demo.example.com", "Arjun Desai", "AP_CLERK", 100_000_00),
    ("divya.sharma@acme-demo.example.com", "Divya Sharma", "AP_CLERK", 100_000_00),
    ("siddharth.verma@acme-demo.example.com", "Siddharth Verma", "VIEWER", 0),
    ("kavya.joshi@acme-demo.example.com", "Kavya Joshi", "VIEWER", 0),
    ("nikhil.bose@acme-demo.example.com", "Nikhil Bose", "VIEWER", 0),
]


def ensure_demo_organizations(
    session: Session,
    *,
    settings: Settings,
    primary_slug: str = "acme-distribution-demo",
) -> dict[str, object]:
    """Create or resume primary & secondary demo organizations; refuses real orgs."""
    now = datetime.now(UTC)
    existing = session.exec(select(Organization).where(Organization.slug == primary_slug)).first()
    if existing is not None and "DEMO" not in existing.name.upper():
        raise RuntimeError(
            f"Refusing to seed non-demo organization '{existing.name}' ({existing.id})."
        )

    if existing is None:
        org_id = (
            "org-demo-acme-fy2627"
            if primary_slug == "acme-distribution-demo"
            else f"org-demo-{primary_slug[:18]}"
        )
        primary_org = Organization(
            id=org_id,
            name="Acme Distribution Pvt. Ltd. — DEMO",
            slug=primary_slug,
            status="active",
            created_at=now,
        )
        session.add(primary_org)
        session.flush()
    else:
        primary_org = existing
        org_id = primary_org.id

    # Secondary isolated org for tenant-isolation verification
    sec_slug = "horizon-packaging-demo"
    sec_org = session.exec(select(Organization).where(Organization.slug == sec_slug)).first()
    if sec_org is None:
        sec_org = Organization(
            id="org-demo-horizon-pkg",
            name="Horizon Packaging & Trading Co. — DEMO",
            slug=sec_slug,
            status="active",
            created_at=now,
        )
        session.add(sec_org)
        session.flush()

    demo_password = os.environ.get("DEMO_USER_PASSWORD") or secrets.token_urlsafe(16)
    pw_hash = hash_password(demo_password)

    user_ids: dict[str, str] = {}
    mfa_secrets: dict[str, str] = {}
    for email, full_name, role, limit_paise in TEAM_ROSTER:
        user = session.exec(select(User).where(User.email == email)).first()
        if user is None:
            totp_secret = generate_mfa_secret()
            user = User(
                id=f"usr-demo-{uuid.uuid5(uuid.NAMESPACE_DNS, email).hex[:10]}",
                email=email,
                full_name=full_name,
                password_hash=pw_hash,
                email_verified=True,
                mfa_enabled=True,
                mfa_secret_enc=encrypt_mfa_secret(totp_secret, settings),
                is_active=True,
                created_at=now,
            )
            session.add(user)
            session.flush()
            mfa_secrets[email] = totp_secret
        user_ids[email] = user.id

        set_tenant_context(session, org_id)
        mem = session.exec(
            select(OrganizationMembership).where(
                OrganizationMembership.org_id == org_id,
                OrganizationMembership.user_id == user.id,
            )
        ).first()
        if mem is None:
            session.add(
                OrganizationMembership(
                    id=f"mem-demo-{uuid.uuid5(uuid.NAMESPACE_DNS, org_id + email).hex[:10]}",
                    org_id=org_id,
                    user_id=user.id,
                    role=role,
                    approval_limit_paise=limit_paise,
                    is_active=True,
                    created_at=now,
                )
            )

    # Secondary org gets one admin so cross-tenant tests work
    sec_email = "admin@horizon-demo.example.com"
    sec_user = session.exec(select(User).where(User.email == sec_email)).first()
    if sec_user is None:
        sec_user = User(
            id="usr-demo-horizon-adm",
            email=sec_email,
            full_name="Horizon Demo Admin",
            password_hash=pw_hash,
            email_verified=True,
            mfa_enabled=False,
            is_active=True,
            created_at=now,
        )
        session.add(sec_user)
        session.flush()
    set_tenant_context(session, sec_org.id)
    if (
        session.exec(
            select(OrganizationMembership).where(
                OrganizationMembership.org_id == sec_org.id,
                OrganizationMembership.user_id == sec_user.id,
            )
        ).first()
        is None
    ):
        session.add(
            OrganizationMembership(
                id="mem-demo-horizon-adm",
                org_id=sec_org.id,
                user_id=sec_user.id,
                role="FINANCE_ADMIN",
                approval_limit_paise=10_000_000_00,
                is_active=True,
                created_at=now,
            )
        )

    # Policy + MemoryBankMapping for primary org
    org_tag = uuid.uuid5(uuid.NAMESPACE_DNS, org_id).hex[:6].upper()
    set_tenant_context(session, org_id)
    if (
        session.exec(select(Policy).where(Policy.org_id == org_id, Policy.is_current)).first()
        is None
    ):
        session.add(
            Policy(
                id=f"POL-DEMO-{org_tag}",
                org_id=org_id,
                version="POL-2026-Q3-DEMO",
                effective_from=datetime(2026, 4, 1, tzinfo=UTC),
                is_current=True,
                rate_tolerance_bps=250,
                extra_charge_limit_paise=500000,
                require_grn=True,
                deadline_warning_days=3,
            )
        )
    bank_id = f"ledgerloop-demo-{org_tag.lower()}-2026"
    if (
        session.exec(select(MemoryBankMapping).where(MemoryBankMapping.org_id == org_id)).first()
        is None
    ):
        session.add(
            MemoryBankMapping(
                id=f"MBM-DEMO-{org_tag}",
                org_id=org_id,
                bank_id=bank_id,
                bank_name="Acme Distribution Demo Institutional Memory",
                created_at=now,
            )
        )

    set_tenant_context(session, sec_org.id)
    if (
        session.exec(
            select(MemoryBankMapping).where(MemoryBankMapping.org_id == sec_org.id)
        ).first()
        is None
    ):
        session.add(
            MemoryBankMapping(
                id="MBM-DEMO-HORIZON",
                org_id=sec_org.id,
                bank_id="ledgerloop-demo-horizon-2026",
                bank_name="Horizon Packaging Demo Memory",
                created_at=now,
            )
        )

    session.commit()
    set_tenant_context(session, org_id)
    return {
        "primary_org_id": org_id,
        "secondary_org_id": sec_org.id,
        "admin_user_id": user_ids[TEAM_ROSTER[0][0]],
        "checker_user_id": user_ids[TEAM_ROSTER[2][0]],
        "clerk_user_id": user_ids[TEAM_ROSTER[5][0]],
        "user_ids": user_ids,
        "demo_password_set": bool(os.environ.get("DEMO_USER_PASSWORD")),
        "hindsight_bank_id": bank_id,
    }
