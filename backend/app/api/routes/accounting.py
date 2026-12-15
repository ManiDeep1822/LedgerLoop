from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.core.auth import (
    AuthContext,
    get_current_auth,
    get_tenant_session,
    require_csrf,
    require_roles,
)
from app.core.errors import AppError
from app.core.tenant import set_tenant_context
from app.models.entities import Account, AccountingPeriod, FiscalYear, Journal, JournalLine
from app.services.accounting import (
    compute_general_ledger,
    compute_trial_balance,
    create_account,
    create_draft_journal,
    create_fiscal_year_with_periods,
    delete_account,
    post_journal,
    reverse_journal,
    seed_starter_coa,
    transition_period_status,
    update_account,
    update_draft_journal,
)

router = APIRouter(tags=["accounting"])

COA_ADMIN_ROLES = ("CONTROLLER", "FINANCE_ADMIN")
JOURNAL_CREATE_ROLES = ("AP_ANALYST", "AP_LEAD", "CONTROLLER", "FINANCE_ADMIN")
JOURNAL_POST_ROLES = ("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN")


class AccountCreateIn(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    account_type: str
    parent_account_id: str | None = None
    is_control_account: bool = False
    is_postable: bool = True
    normal_balance: str | None = None
    currency_restriction: str | None = None


class AccountUpdateIn(BaseModel):
    name: str | None = None
    parent_account_id: str | None = None
    is_postable: bool | None = None
    is_control_account: bool | None = None
    currency_restriction: str | None = None
    status: str | None = None


class BootstrapTemplateIn(BaseModel):
    template: str = "india_standard"


class CustomPeriodIn(BaseModel):
    name: str
    start_date: date
    end_date: date


class FiscalYearCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    start_date: date
    end_date: date
    auto_generate_monthly: bool = True
    custom_periods: list[CustomPeriodIn] | None = None


class PeriodActionIn(BaseModel):
    reason: str | None = None


class JournalLineIn(BaseModel):
    account_id: str
    debit_paise: int = Field(default=0, ge=0)
    credit_paise: int = Field(default=0, ge=0)
    description: str = ""
    vendor_id: str | None = None
    customer_ref: str | None = None
    cost_center: str | None = None


class JournalCreateIn(BaseModel):
    journal_type: str = "manual"
    transaction_date: date
    period_id: str
    description: str = Field(min_length=1, max_length=500)
    currency: str = "INR"
    exchange_rate: Decimal = Field(default=Decimal("1.000000"))
    lines: list[JournalLineIn] = Field(min_length=2)
    source_type: str | None = None
    source_id: str | None = None
    idempotency_key: str | None = None


class JournalUpdateIn(BaseModel):
    transaction_date: date | None = None
    period_id: str | None = None
    description: str | None = None
    currency: str | None = None
    exchange_rate: Decimal | None = None
    lines: list[JournalLineIn] | None = None


class JournalPostIn(BaseModel):
    require_maker_checker: bool = False


class JournalReverseIn(BaseModel):
    reversal_date: date
    period_id: str
    description: str | None = None


def _serialize_account(a: Account) -> dict[str, Any]:
    return {
        "id": a.id,
        "org_id": a.org_id,
        "code": a.code,
        "name": a.name,
        "account_type": a.account_type,
        "parent_account_id": a.parent_account_id,
        "is_control_account": a.is_control_account,
        "is_postable": a.is_postable,
        "normal_balance": a.normal_balance,
        "currency_restriction": a.currency_restriction,
        "status": a.status,
        "created_at": a.created_at.isoformat(),
        "updated_at": a.updated_at.isoformat(),
    }


def _serialize_period(p: AccountingPeriod) -> dict[str, Any]:
    return {
        "id": p.id,
        "org_id": p.org_id,
        "fiscal_year_id": p.fiscal_year_id,
        "name": p.name,
        "period_number": p.period_number,
        "start_date": p.start_date.isoformat(),
        "end_date": p.end_date.isoformat(),
        "status": p.status,
        "closed_by_user_id": p.closed_by_user_id,
        "closed_at": p.closed_at.isoformat() if p.closed_at else None,
    }


def _serialize_journal(
    session: Session,
    j: Journal,
    lines: list[JournalLine] | None = None,
) -> dict[str, Any]:
    if lines is None:
        lines = list(
            session.exec(
                select(JournalLine)
                .where(JournalLine.org_id == j.org_id, JournalLine.journal_id == j.id)
                .order_by(JournalLine.line_number)
            ).all()
        )
    acct_ids = {ln.account_id for ln in lines}
    acct_map: dict[str, Account] = {}
    if acct_ids:
        for a in session.exec(
            select(Account).where(Account.org_id == j.org_id, Account.id.in_(acct_ids))
        ).all():
            acct_map[a.id] = a

    total_func_debit = sum(ln.functional_debit_paise for ln in lines)
    total_func_credit = sum(ln.functional_credit_paise for ln in lines)
    return {
        "id": j.id,
        "org_id": j.org_id,
        "journal_number": j.journal_number,
        "journal_type": j.journal_type,
        "transaction_date": j.transaction_date.isoformat(),
        "period_id": j.period_id,
        "description": j.description,
        "source_type": j.source_type,
        "source_id": j.source_id,
        "idempotency_key": j.idempotency_key,
        "currency": j.currency,
        "exchange_rate": str(j.exchange_rate),
        "status": j.status,
        "created_by_user_id": j.created_by_user_id,
        "posted_by_user_id": j.posted_by_user_id,
        "posted_at": j.posted_at.isoformat() if j.posted_at else None,
        "reversed_journal_id": j.reversed_journal_id,
        "reversed_by_journal_id": j.reversed_by_journal_id,
        "created_at": j.created_at.isoformat(),
        "total_functional_debit_paise": total_func_debit,
        "total_functional_credit_paise": total_func_credit,
        "is_balanced": total_func_debit > 0 and total_func_debit == total_func_credit,
        "lines": [
            {
                "id": ln.id,
                "line_number": ln.line_number,
                "account_id": ln.account_id,
                "account_code": acct_map[ln.account_id].code if ln.account_id in acct_map else None,
                "account_name": acct_map[ln.account_id].name if ln.account_id in acct_map else None,
                "debit_paise": ln.debit_paise,
                "credit_paise": ln.credit_paise,
                "transaction_currency": ln.transaction_currency,
                "functional_debit_paise": ln.functional_debit_paise,
                "functional_credit_paise": ln.functional_credit_paise,
                "description": ln.description,
                "vendor_id": ln.vendor_id,
                "customer_ref": ln.customer_ref,
                "cost_center": ln.cost_center,
            }
            for ln in lines
        ],
    }


@router.get("/accounting/accounts")
def list_accounts(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    account_type: str | None = None,
    status: str | None = None,
    postable_only: bool = False,
) -> dict[str, Any]:
    stmt = select(Account).where(Account.org_id == auth.org_id).order_by(Account.code)
    if account_type:
        stmt = stmt.where(Account.account_type == account_type)
    if status:
        stmt = stmt.where(Account.status == status)
    if postable_only:
        stmt = stmt.where(Account.is_postable == True)  # noqa: E712
    items = session.exec(stmt).all()
    return {"items": [_serialize_account(a) for a in items]}


@router.post("/accounting/accounts/bootstrap-template")
def bootstrap_coa_template(
    body: BootstrapTemplateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*COA_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    created = seed_starter_coa(
        session,
        auth.org_id,
        template=body.template,
        actor_user_id=auth.user_id,
    )
    created_ids = [a.id for a in created]
    session.commit()
    set_tenant_context(session, auth.org_id)
    all_accts = session.exec(
        select(Account).where(Account.org_id == auth.org_id).order_by(Account.code)
    ).all()
    return {"created_count": len(created_ids), "items": [_serialize_account(a) for a in all_accts]}


@router.post("/accounting/accounts")
def create_account_route(
    body: AccountCreateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*COA_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    acct = create_account(
        session,
        org_id=auth.org_id,
        actor_user_id=auth.user_id,
        code=body.code,
        name=body.name,
        account_type=body.account_type,
        parent_account_id=body.parent_account_id,
        is_control_account=body.is_control_account,
        is_postable=body.is_postable,
        normal_balance=body.normal_balance,
        currency_restriction=body.currency_restriction,
    )
    acct_id = acct.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(Account).where(Account.org_id == auth.org_id, Account.id == acct_id)
    ).one()
    return _serialize_account(fresh)


@router.patch("/accounting/accounts/{account_id}")
def update_account_route(
    account_id: str,
    body: AccountUpdateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*COA_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    acct = update_account(
        session,
        org_id=auth.org_id,
        account_id=account_id,
        actor_user_id=auth.user_id,
        name=body.name,
        parent_account_id=body.parent_account_id,
        is_postable=body.is_postable,
        is_control_account=body.is_control_account,
        currency_restriction=body.currency_restriction,
        status=body.status,
    )
    acct_id = acct.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(Account).where(Account.org_id == auth.org_id, Account.id == acct_id)
    ).one()
    return _serialize_account(fresh)


@router.delete("/accounting/accounts/{account_id}")
def delete_account_route(
    account_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*COA_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    delete_account(
        session,
        org_id=auth.org_id,
        account_id=account_id,
        actor_user_id=auth.user_id,
    )
    session.commit()
    return {"deleted": True, "id": account_id}


@router.get("/accounting/fiscal-years")
def list_fiscal_years(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    fys = session.exec(
        select(FiscalYear)
        .where(FiscalYear.org_id == auth.org_id)
        .order_by(FiscalYear.start_date.desc())
    ).all()
    periods = session.exec(
        select(AccountingPeriod)
        .where(AccountingPeriod.org_id == auth.org_id)
        .order_by(AccountingPeriod.start_date)
    ).all()
    return {
        "fiscal_years": [
            {
                "id": fy.id,
                "name": fy.name,
                "start_date": fy.start_date.isoformat(),
                "end_date": fy.end_date.isoformat(),
                "status": fy.status,
            }
            for fy in fys
        ],
        "periods": [_serialize_period(p) for p in periods],
    }


@router.post("/accounting/fiscal-years")
def create_fiscal_year_route(
    body: FiscalYearCreateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*COA_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    fy, periods = create_fiscal_year_with_periods(
        session,
        org_id=auth.org_id,
        actor_user_id=auth.user_id,
        name=body.name,
        start_date=body.start_date,
        end_date=body.end_date,
        auto_generate_monthly=body.auto_generate_monthly,
        custom_periods=[p.model_dump() for p in body.custom_periods]
        if body.custom_periods
        else None,
    )
    fy_id = fy.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh_fy = session.exec(
        select(FiscalYear).where(FiscalYear.org_id == auth.org_id, FiscalYear.id == fy_id)
    ).one()
    fresh_periods = session.exec(
        select(AccountingPeriod)
        .where(AccountingPeriod.org_id == auth.org_id, AccountingPeriod.fiscal_year_id == fy_id)
        .order_by(AccountingPeriod.period_number)
    ).all()
    return {
        "fiscal_year": {
            "id": fresh_fy.id,
            "name": fresh_fy.name,
            "start_date": fresh_fy.start_date.isoformat(),
            "end_date": fresh_fy.end_date.isoformat(),
            "status": fresh_fy.status,
        },
        "periods": [_serialize_period(p) for p in fresh_periods],
    }


@router.get("/accounting/periods")
def list_periods(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    status: str | None = None,
) -> dict[str, Any]:
    stmt = (
        select(AccountingPeriod)
        .where(AccountingPeriod.org_id == auth.org_id)
        .order_by(AccountingPeriod.start_date)
    )
    if status:
        stmt = stmt.where(AccountingPeriod.status == status)
    periods = session.exec(stmt).all()
    return {"items": [_serialize_period(p) for p in periods]}


@router.post("/accounting/periods/{period_id}/close")
def close_period_route(
    period_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*COA_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
    body: PeriodActionIn | None = None,
) -> dict[str, Any]:
    p = transition_period_status(
        session,
        org_id=auth.org_id,
        period_id=period_id,
        actor_user_id=auth.user_id,
        target_status="closed",
        reason=body.reason if body else None,
    )
    pid = p.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(AccountingPeriod).where(
            AccountingPeriod.org_id == auth.org_id, AccountingPeriod.id == pid
        )
    ).one()
    return _serialize_period(fresh)


@router.post("/accounting/periods/{period_id}/reopen")
def reopen_period_route(
    period_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*COA_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
    body: PeriodActionIn | None = None,
) -> dict[str, Any]:
    p = transition_period_status(
        session,
        org_id=auth.org_id,
        period_id=period_id,
        actor_user_id=auth.user_id,
        target_status="open",
        reason=body.reason if body else None,
    )
    pid = p.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(AccountingPeriod).where(
            AccountingPeriod.org_id == auth.org_id, AccountingPeriod.id == pid
        )
    ).one()
    return _serialize_period(fresh)


@router.post("/accounting/periods/{period_id}/lock")
def lock_period_route(
    period_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*COA_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
    body: PeriodActionIn | None = None,
) -> dict[str, Any]:
    p = transition_period_status(
        session,
        org_id=auth.org_id,
        period_id=period_id,
        actor_user_id=auth.user_id,
        target_status="locked",
        reason=body.reason if body else None,
    )
    pid = p.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(AccountingPeriod).where(
            AccountingPeriod.org_id == auth.org_id, AccountingPeriod.id == pid
        )
    ).one()
    return _serialize_period(fresh)


@router.get("/accounting/journals")
def list_journals(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    status: str | None = None,
    period_id: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> dict[str, Any]:
    stmt = (
        select(Journal)
        .where(Journal.org_id == auth.org_id)
        .order_by(Journal.transaction_date.desc(), Journal.created_at.desc())
    )
    if status:
        stmt = stmt.where(Journal.status == status)
    if period_id:
        stmt = stmt.where(Journal.period_id == period_id)
    all_rows = session.exec(stmt).all()
    total = len(all_rows)
    start = (page - 1) * page_size
    items = all_rows[start : start + page_size]
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_serialize_journal(session, j) for j in items],
    }


@router.post("/accounting/journals")
def create_journal_route(
    body: JournalCreateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*JOURNAL_CREATE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    j, _ = create_draft_journal(
        session,
        org_id=auth.org_id,
        user_id=auth.user_id,
        journal_type=body.journal_type,
        transaction_date=body.transaction_date,
        period_id=body.period_id,
        description=body.description,
        currency=body.currency,
        exchange_rate=body.exchange_rate,
        lines=[ln.model_dump() for ln in body.lines],
        source_type=body.source_type,
        source_id=body.source_id,
        idempotency_key=body.idempotency_key,
    )
    jid = j.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(Journal).where(Journal.org_id == auth.org_id, Journal.id == jid)
    ).one()
    return _serialize_journal(session, fresh)


@router.get("/accounting/journals/{journal_id}")
def get_journal_route(
    journal_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    j = session.exec(
        select(Journal).where(Journal.org_id == auth.org_id, Journal.id == journal_id)
    ).first()
    if j is None:
        raise AppError(404, "JOURNAL_NOT_FOUND", "Journal not found.")
    return _serialize_journal(session, j)


@router.patch("/accounting/journals/{journal_id}")
def update_journal_route(
    journal_id: str,
    body: JournalUpdateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*JOURNAL_CREATE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    j, _ = update_draft_journal(
        session,
        org_id=auth.org_id,
        journal_id=journal_id,
        user_id=auth.user_id,
        transaction_date=body.transaction_date,
        period_id=body.period_id,
        description=body.description,
        currency=body.currency,
        exchange_rate=body.exchange_rate,
        lines=[ln.model_dump() for ln in body.lines] if body.lines is not None else None,
    )
    jid = j.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(Journal).where(Journal.org_id == auth.org_id, Journal.id == jid)
    ).one()
    return _serialize_journal(session, fresh)


@router.post("/accounting/journals/{journal_id}/post")
def post_journal_route(
    journal_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*JOURNAL_POST_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
    body: JournalPostIn | None = None,
) -> dict[str, Any]:
    j, _ = post_journal(
        session,
        org_id=auth.org_id,
        journal_id=journal_id,
        posted_by_user_id=auth.user_id,
        require_maker_checker=body.require_maker_checker if body else False,
    )
    jid = j.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(Journal).where(Journal.org_id == auth.org_id, Journal.id == jid)
    ).one()
    return _serialize_journal(session, fresh)


@router.post("/accounting/journals/{journal_id}/reverse")
def reverse_journal_route(
    journal_id: str,
    body: JournalReverseIn,
    auth: Annotated[AuthContext, Depends(require_roles(*JOURNAL_POST_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    orig, rev = reverse_journal(
        session,
        org_id=auth.org_id,
        journal_id=journal_id,
        actor_user_id=auth.user_id,
        reversal_date=body.reversal_date,
        period_id=body.period_id,
        description=body.description,
    )
    orig_id = orig.id
    rev_id = rev.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh_orig = session.exec(
        select(Journal).where(Journal.org_id == auth.org_id, Journal.id == orig_id)
    ).one()
    fresh_rev = session.exec(
        select(Journal).where(Journal.org_id == auth.org_id, Journal.id == rev_id)
    ).one()
    return {
        "original": _serialize_journal(session, fresh_orig),
        "reversal": _serialize_journal(session, fresh_rev),
    }


@router.get("/accounting/ledger")
def general_ledger_route(
    account_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    from_date: date | None = None,
    to_date: date | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    return compute_general_ledger(
        session,
        org_id=auth.org_id,
        account_id=account_id,
        from_date=from_date,
        to_date=to_date,
        page=page,
        page_size=page_size,
    )


@router.get("/accounting/ledger/export.csv")
def export_general_ledger_csv(
    account_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    from_date: date | None = None,
    to_date: date | None = None,
) -> Response:
    data = compute_general_ledger(
        session,
        org_id=auth.org_id,
        account_id=account_id,
        from_date=from_date,
        to_date=to_date,
        page=1,
        page_size=10000,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Date",
            "Journal Number",
            "Type",
            "Status",
            "Description",
            "Debit (INR)",
            "Credit (INR)",
            "Running Balance (INR)",
        ]
    )
    for row in data["items"]:
        writer.writerow(
            [
                row["transaction_date"],
                row["journal_number"],
                row["journal_type"],
                row["journal_status"],
                row["description"],
                f"{row['debit_paise'] / 100:.2f}",
                f"{row['credit_paise'] / 100:.2f}",
                f"{row['running_balance_paise'] / 100:.2f}",
            ]
        )
    filename = f"ledger-{data['account']['code']}.csv"
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/reports/trial-balance")
def trial_balance_route(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    period_id: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    return compute_trial_balance(
        session,
        org_id=auth.org_id,
        period_id=period_id,
        from_date=from_date,
        to_date=to_date,
    )
