from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.core.auth import (
    WRITE_ROLES,
    AuthContext,
    get_tenant_session,
    require_csrf,
    require_roles,
)
from app.core.errors import AppError
from app.core.security import ALL_ROLES
from app.core.tenant import set_tenant_context
from app.models.entities import Customer
from app.services.customers import (
    archive_customer,
    create_customer,
    get_customer_statement,
    serialize_customer,
    update_customer,
)

router = APIRouter(tags=["customers"])
LEAD_ROLES = ("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN")


class CustomerIn(BaseModel):
    customer_code: str = Field(min_length=2, max_length=32)
    legal_name: str = Field(min_length=2, max_length=160)
    trading_name: str = ""
    gstin: str | None = None
    pan: str | None = None
    contact_name: str = ""
    contact_email: str = ""
    contact_phone: str = ""
    billing_address: str = ""
    shipping_address: str = ""
    payment_terms_days: int = Field(default=30, ge=0, le=365)
    credit_limit_paise: int = Field(default=0, ge=0)
    currency: str = "INR"


class CustomerPatchIn(BaseModel):
    legal_name: str | None = None
    trading_name: str | None = None
    gstin: str | None = None
    pan: str | None = None
    contact_name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    billing_address: str | None = None
    shipping_address: str | None = None
    payment_terms_days: int | None = None
    credit_limit_paise: int | None = None
    currency: str | None = None


@router.get("/customers")
def list_customers_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    q: str = "",
    status: str = "",
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    stmt = select(Customer).where(Customer.org_id == auth.org_id)
    if status:
        stmt = stmt.where(Customer.status == status)
    if q.strip():
        needle = f"%{q.strip()}%"
        stmt = stmt.where(
            Customer.legal_name.ilike(needle) | Customer.customer_code.ilike(needle)
        )
    all_rows = list(session.exec(stmt.order_by(Customer.created_at.desc())).all())
    sliced = all_rows[offset : offset + limit]
    return {"total": len(all_rows), "items": [serialize_customer(c) for c in sliced]}


@router.post("/customers", status_code=201)
def create_customer_route(
    body: CustomerIn,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    cust = create_customer(
        session,
        org_id=auth.org_id,
        actor_user_id=auth.user_id,
        **body.model_dump(),
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(cust)
    return serialize_customer(cust)


@router.get("/customers/{customer_id}")
def get_customer_route(
    customer_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    cust = session.exec(
        select(Customer).where(Customer.org_id == auth.org_id, Customer.id == customer_id)
    ).first()
    if cust is None:
        raise AppError(404, "CUSTOMER_NOT_FOUND", "Customer not found.")
    return serialize_customer(cust)


@router.patch("/customers/{customer_id}")
def update_customer_route(
    customer_id: str,
    body: CustomerPatchIn,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    cust = update_customer(
        session,
        org_id=auth.org_id,
        customer_id=customer_id,
        actor_user_id=auth.user_id,
        updates=body.model_dump(exclude_none=True),
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(cust)
    return serialize_customer(cust)


@router.post("/customers/{customer_id}/archive")
def archive_customer_route(
    customer_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    cust = archive_customer(
        session, org_id=auth.org_id, customer_id=customer_id, actor_user_id=auth.user_id
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(cust)
    return serialize_customer(cust)


@router.get("/customers/{customer_id}/statement")
def customer_statement_route(
    customer_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    return get_customer_statement(session, org_id=auth.org_id, customer_id=customer_id)
