from __future__ import annotations

import csv
import io
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from sqlmodel import Session

from app.core.auth import AuthContext, get_tenant_session, require_roles
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import ALL_ROLES, api_rate_limiter
from app.services.reporting import (
    compute_balance_sheet,
    compute_cash_flow,
    compute_executive_dashboard,
    compute_financial_ratios,
    compute_profit_and_loss,
    get_account_drilldown,
)

router = APIRouter(tags=["reporting"])


def _default_fy_dates() -> tuple[date, date]:
    today = date.today()
    start = date(today.year, 4, 1) if today.month >= 4 else date(today.year - 1, 4, 1)
    return start, today


@router.get("/dashboard")
def executive_dashboard_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    s, e = _default_fy_dates()
    return compute_executive_dashboard(
        session, org_id=auth.org_id, from_date=from_date or s, to_date=to_date or e
    )


@router.get("/reports/balance-sheet")
def balance_sheet_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    as_of: date | None = None,
    compare_as_of: date | None = None,
    format: str = "json",
) -> Any:
    res = compute_balance_sheet(
        session,
        org_id=auth.org_id,
        as_of=as_of or date.today(),
        compare_as_of=compare_as_of,
    )
    if format == "csv":
        if not api_rate_limiter.check_and_record(
            f"report_export:{auth.org_id}:{auth.user_id}",
            session=session,
            enabled=get_settings().rate_limit_enabled,
        ):
            raise AppError(429, "RATE_LIMITED", "Too many report exports. Please wait and retry.")
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Section", "Code", "Account", "Balance Paise"])
        p = res["primary"]
        for sec, rows in (
            ("Current Assets", p["current_assets"]),
            ("Non-Current Assets", p["non_current_assets"]),
            ("Current Liabilities", p["current_liabilities"]),
            ("Non-Current Liabilities", p["non_current_liabilities"]),
            ("Equity", p["equity"]),
        ):
            for r in rows:
                w.writerow([sec, r["code"], r["name"], r["balance_paise"]])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="balance-sheet.csv"'},
        )
    return res


@router.get("/reports/profit-loss")
def profit_loss_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    from_date: date | None = None,
    to_date: date | None = None,
    compare_from: date | None = None,
    compare_to: date | None = None,
    format: str = "json",
) -> Any:
    s, e = _default_fy_dates()
    res = compute_profit_and_loss(
        session,
        org_id=auth.org_id,
        from_date=from_date or s,
        to_date=to_date or e,
        compare_from=compare_from,
        compare_to=compare_to,
    )
    if format == "csv":
        if not api_rate_limiter.check_and_record(
            f"report_export:{auth.org_id}:{auth.user_id}",
            session=session,
            enabled=get_settings().rate_limit_enabled,
        ):
            raise AppError(429, "RATE_LIMITED", "Too many report exports. Please wait and retry.")
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Section", "Code", "Account", "Amount Paise"])
        p = res["primary"]
        for sec, rows in (
            ("Revenue", p["revenue"]),
            ("Direct Costs", p["direct_costs"]),
            ("Operating Expenses", p["operating_expenses"]),
            ("Finance Costs", p["finance_costs"]),
            ("Tax Expense", p["tax_expense"]),
        ):
            for r in rows:
                w.writerow([sec, r["code"], r["name"], r["amount_paise"]])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="profit-loss.csv"'},
        )
    return res


@router.get("/reports/cash-flow")
def cash_flow_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    from_date: date | None = None,
    to_date: date | None = None,
    format: str = "json",
) -> Any:
    s, e = _default_fy_dates()
    res = compute_cash_flow(
        session, org_id=auth.org_id, from_date=from_date or s, to_date=to_date or e
    )
    if format == "csv":
        if not api_rate_limiter.check_and_record(
            f"report_export:{auth.org_id}:{auth.user_id}",
            session=session,
            enabled=get_settings().rate_limit_enabled,
        ):
            raise AppError(429, "RATE_LIMITED", "Too many report exports. Please wait and retry.")
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Activity", "Journal", "Date", "Description", "Cash Delta Paise"])
        for sec, rows in (
            ("Operating", res["operating_activities"]),
            ("Investing", res["investing_activities"]),
            ("Financing", res["financing_activities"]),
            ("Unclassified", res["unclassified_exceptions"]),
        ):
            for r in rows:
                w.writerow(
                    [sec, r["journal_number"], r["date"], r["description"], r["cash_delta_paise"]]
                )
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="cash-flow.csv"'},
        )
    return res


@router.get("/reports/financial-ratios")
def financial_ratios_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    as_of: date | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    s, e = _default_fy_dates()
    return compute_financial_ratios(
        session,
        org_id=auth.org_id,
        as_of=as_of or e,
        from_date=from_date or s,
        to_date=to_date or e,
    )


@router.get("/reports/drilldown")
def account_drilldown_route(
    account_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    return get_account_drilldown(
        session,
        org_id=auth.org_id,
        account_id=account_id,
        from_date=from_date,
        to_date=to_date,
    )
