from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.core.auth import (
    AuthContext,
    get_tenant_session,
    require_csrf,
    require_roles,
)
from app.core.errors import AppError
from app.core.security import ALL_ROLES
from app.core.tenant import set_tenant_context
from app.models.entities import BankAccount, BankStatement, BankStatementLine
from app.services.banking import (
    approve_bank_account_change,
    create_bank_account,
    import_bank_statement_csv,
    request_bank_account_change,
    serialize_bank_account,
)

router = APIRouter(tags=["banking"])
LEAD_ROLES = ("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN")
ADMIN_ROLES = ("CONTROLLER", "FINANCE_ADMIN")


class BankAccountIn(BaseModel):
    account_code: str = Field(min_length=2, max_length=32)
    bank_name: str = Field(min_length=2, max_length=120)
    account_number: str = Field(min_length=6, max_length=34)
    ifsc_code: str = Field(min_length=11, max_length=11)
    currency: str = "INR"
    gl_account_id: str | None = None
    opening_balance_paise: int = 0


class BankAccountChangeIn(BaseModel):
    account_number: str | None = None
    ifsc_code: str | None = None
    bank_name: str | None = None


@router.get("/banking/accounts")
def list_bank_accounts_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    rows = list(
        session.exec(
            select(BankAccount)
            .where(BankAccount.org_id == auth.org_id)
            .order_by(BankAccount.created_at.desc())
        ).all()
    )
    return {"items": [serialize_bank_account(b) for b in rows]}


@router.post("/banking/accounts", status_code=201)
def create_bank_account_route(
    body: BankAccountIn,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    acct = create_bank_account(
        session,
        org_id=auth.org_id,
        actor_user_id=auth.user_id,
        **body.model_dump(),
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(acct)
    return serialize_bank_account(acct)


@router.post("/banking/accounts/{bank_account_id}/request-change")
def request_bank_change_route(
    bank_account_id: str,
    body: BankAccountChangeIn,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    acct = request_bank_account_change(
        session,
        org_id=auth.org_id,
        bank_account_id=bank_account_id,
        maker_user_id=auth.user_id,
        **body.model_dump(),
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(acct)
    return serialize_bank_account(acct)


@router.post("/banking/accounts/{bank_account_id}/approve-change")
def approve_bank_change_route(
    bank_account_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    acct = approve_bank_account_change(
        session,
        org_id=auth.org_id,
        bank_account_id=bank_account_id,
        checker_user_id=auth.user_id,
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(acct)
    return serialize_bank_account(acct)


@router.get("/banking/statements")
def list_statements_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    rows = list(
        session.exec(
            select(BankStatement)
            .where(BankStatement.org_id == auth.org_id)
            .order_by(BankStatement.created_at.desc())
        ).all()
    )
    return {
        "items": [
            {
                "id": s.id,
                "bank_account_id": s.bank_account_id,
                "filename": s.filename,
                "adapter_code": s.adapter_code,
                "period_start": s.period_start.isoformat(),
                "period_end": s.period_end.isoformat(),
                "opening_balance_paise": s.opening_balance_paise,
                "closing_balance_paise": s.closing_balance_paise,
                "line_count": s.line_count,
                "status": s.status,
                "validation_notes": s.validation_notes,
                "created_at": s.created_at.isoformat(),
            }
            for s in rows
        ]
    }


@router.post("/banking/statements/import", status_code=201)
async def import_statement_route(
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
    bank_account_id: Annotated[str, Form()],
    file: Annotated[UploadFile, File()],
    opening_balance_paise: Annotated[int | None, Form()] = None,
    closing_balance_paise: Annotated[int | None, Form()] = None,
) -> dict[str, Any]:
    raw = await file.read()
    stmt = import_bank_statement_csv(
        session,
        org_id=auth.org_id,
        bank_account_id=bank_account_id,
        actor_user_id=auth.user_id,
        filename=file.filename or "statement.csv",
        csv_bytes=raw,
        opening_balance_paise=opening_balance_paise,
        closing_balance_paise=closing_balance_paise,
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(stmt)
    return {
        "id": stmt.id,
        "bank_account_id": stmt.bank_account_id,
        "status": stmt.status,
        "line_count": stmt.line_count,
        "validation_notes": stmt.validation_notes,
        "opening_balance_paise": stmt.opening_balance_paise,
        "closing_balance_paise": stmt.closing_balance_paise,
    }


@router.get("/banking/statements/{statement_id}")
def get_statement_detail_route(
    statement_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    stmt = session.exec(
        select(BankStatement).where(
            BankStatement.org_id == auth.org_id, BankStatement.id == statement_id
        )
    ).first()
    if stmt is None:
        raise AppError(404, "STATEMENT_NOT_FOUND", "Bank statement not found.")
    lines = list(
        session.exec(
            select(BankStatementLine)
            .where(
                BankStatementLine.org_id == auth.org_id,
                BankStatementLine.statement_id == stmt.id,
            )
            .order_by(BankStatementLine.line_number.asc())
        ).all()
    )
    return {
        "statement": {
            "id": stmt.id,
            "bank_account_id": stmt.bank_account_id,
            "filename": stmt.filename,
            "period_start": stmt.period_start.isoformat(),
            "period_end": stmt.period_end.isoformat(),
            "opening_balance_paise": stmt.opening_balance_paise,
            "closing_balance_paise": stmt.closing_balance_paise,
            "line_count": stmt.line_count,
            "status": stmt.status,
            "validation_notes": stmt.validation_notes,
        },
        "lines": [
            {
                "id": ln.id,
                "line_number": ln.line_number,
                "txn_date": ln.txn_date.isoformat(),
                "value_date": ln.value_date.isoformat(),
                "description": ln.description,
                "debit_paise": ln.debit_paise,
                "credit_paise": ln.credit_paise,
                "reference": ln.reference,
                "utr": ln.utr,
                "running_balance_paise": ln.running_balance_paise,
                "recon_status": ln.recon_status,
                "matched_paise": ln.matched_paise,
                "duplicate_candidate_of_id": ln.duplicate_candidate_of_id,
            }
            for ln in lines
        ],
    }
