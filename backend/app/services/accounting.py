from __future__ import annotations

import calendar
import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func
from sqlmodel import Session, select

from app.core.errors import AppError
from app.models.entities import (
    Account,
    AccountingPeriod,
    AuditEvent,
    FiscalYear,
    Journal,
    JournalLine,
    PostingIdempotencyRecord,
)

VALID_ACCOUNT_TYPES = {"asset", "liability", "equity", "income", "expense"}
NORMAL_BALANCE_BY_TYPE = {
    "asset": "debit",
    "expense": "debit",
    "liability": "credit",
    "equity": "credit",
    "income": "credit",
}
VALID_JOURNAL_TYPES = {"manual", "opening_balance", "source_linked", "adjustment", "reversal"}

INDIA_STANDARD_COA: list[dict[str, Any]] = [
    {
        "code": "1000",
        "name": "Assets",
        "account_type": "asset",
        "is_postable": False,
        "is_control_account": False,
        "parent_code": None,
    },
    {
        "code": "1100",
        "name": "Cash & Bank",
        "account_type": "asset",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "1000",
    },
    {
        "code": "1200",
        "name": "Accounts Receivable",
        "account_type": "asset",
        "is_postable": True,
        "is_control_account": True,
        "parent_code": "1000",
    },
    {
        "code": "1300",
        "name": "Input GST Receivable",
        "account_type": "asset",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "1000",
    },
    {
        "code": "2000",
        "name": "Liabilities",
        "account_type": "liability",
        "is_postable": False,
        "is_control_account": False,
        "parent_code": None,
    },
    {
        "code": "2100",
        "name": "Accounts Payable",
        "account_type": "liability",
        "is_postable": True,
        "is_control_account": True,
        "parent_code": "2000",
    },
    {
        "code": "2200",
        "name": "Output GST Payable",
        "account_type": "liability",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "2000",
    },
    {
        "code": "2250",
        "name": "Unapplied Customer Cash",
        "account_type": "liability",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "2000",
    },
    {
        "code": "2300",
        "name": "TDS Payable",
        "account_type": "liability",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "2000",
    },
    {
        "code": "3000",
        "name": "Equity",
        "account_type": "equity",
        "is_postable": False,
        "is_control_account": False,
        "parent_code": None,
    },
    {
        "code": "3100",
        "name": "Retained Earnings",
        "account_type": "equity",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "3000",
    },
    {
        "code": "3200",
        "name": "Opening Balance Offset",
        "account_type": "equity",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "3000",
    },
    {
        "code": "4000",
        "name": "Income",
        "account_type": "income",
        "is_postable": False,
        "is_control_account": False,
        "parent_code": None,
    },
    {
        "code": "4100",
        "name": "Operating Revenue",
        "account_type": "income",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "4000",
    },
    {
        "code": "5000",
        "name": "Expenses",
        "account_type": "expense",
        "is_postable": False,
        "is_control_account": False,
        "parent_code": None,
    },
    {
        "code": "5100",
        "name": "Cost of Goods Sold",
        "account_type": "expense",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "5000",
    },
    {
        "code": "5200",
        "name": "Operating Expenses",
        "account_type": "expense",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "5000",
    },
    {
        "code": "5300",
        "name": "Software & Cloud Subscriptions",
        "account_type": "expense",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "5000",
    },
    {
        "code": "5400",
        "name": "Bank Charges & Fees",
        "account_type": "expense",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "5000",
    },
    {
        "code": "5410",
        "name": "Bad Debt Write-Off",
        "account_type": "expense",
        "is_postable": True,
        "is_control_account": False,
        "parent_code": "5000",
    },
]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def convert_to_functional_paise(amount_paise: int, exchange_rate: Decimal) -> int:
    """Convert minor units using deterministic Decimal ROUND_HALF_UP arithmetic."""
    if amount_paise < 0:
        raise AppError(422, "NEGATIVE_AMOUNT", "Amount cannot be negative.")
    if exchange_rate <= Decimal("0"):
        raise AppError(422, "INVALID_EXCHANGE_RATE", "Exchange rate must be positive.")
    result = (Decimal(amount_paise) * exchange_rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(result)


def _record_audit(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str | None,
    event_type: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditEvent(
            id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
            org_id=org_id,
            actor=actor_user_id or "system",
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            payload_json=payload or {},
        )
    )


def seed_starter_coa(
    session: Session,
    org_id: str,
    template: str = "india_standard",
    actor_user_id: str | None = None,
) -> list[Account]:
    """Idempotently seed a hierarchical Chart of Accounts with zero fake balances."""
    if template != "india_standard":
        raise AppError(422, "UNSUPPORTED_COA_TEMPLATE", f"Unknown COA template: {template}")
    existing = session.exec(select(Account).where(Account.org_id == org_id)).all()
    by_code: dict[str, Account] = {a.code: a for a in existing}
    created: list[Account] = []
    for item in INDIA_STANDARD_COA:
        if item["code"] in by_code:
            continue
        parent_id = by_code[item["parent_code"]].id if item["parent_code"] else None
        acct = Account(
            id=f"ACC-{uuid.uuid4().hex[:12].upper()}",
            org_id=org_id,
            code=item["code"],
            name=item["name"],
            account_type=item["account_type"],
            parent_account_id=parent_id,
            is_control_account=item["is_control_account"],
            is_postable=item["is_postable"],
            normal_balance=NORMAL_BALANCE_BY_TYPE[item["account_type"]],
            status="active",
        )
        session.add(acct)
        session.flush()
        by_code[acct.code] = acct
        created.append(acct)
    if created:
        _record_audit(
            session,
            org_id=org_id,
            actor_user_id=actor_user_id,
            event_type="coa.template_seeded",
            entity_type="account",
            entity_id=org_id,
            payload={"template": template, "created_count": len(created)},
        )
    return created


def create_account(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    code: str,
    name: str,
    account_type: str,
    parent_account_id: str | None = None,
    is_control_account: bool = False,
    is_postable: bool = True,
    normal_balance: str | None = None,
    currency_restriction: str | None = None,
) -> Account:
    clean_code = code.strip()
    clean_name = name.strip()
    if not clean_code or not clean_name:
        raise AppError(422, "INVALID_ACCOUNT", "Account code and name are required.")
    if account_type not in VALID_ACCOUNT_TYPES:
        raise AppError(422, "INVALID_ACCOUNT_TYPE", f"Invalid account_type: {account_type}")
    dup = session.exec(
        select(Account).where(Account.org_id == org_id, Account.code == clean_code)
    ).first()
    if dup is not None:
        raise AppError(409, "DUPLICATE_ACCOUNT_CODE", f"Account code {clean_code} already exists.")

    resolved_normal = normal_balance or NORMAL_BALANCE_BY_TYPE[account_type]
    if resolved_normal not in {"debit", "credit"}:
        raise AppError(422, "INVALID_NORMAL_BALANCE", "normal_balance must be debit or credit.")

    if parent_account_id:
        parent = session.exec(
            select(Account).where(Account.org_id == org_id, Account.id == parent_account_id)
        ).first()
        if parent is None:
            raise AppError(
                404, "PARENT_ACCOUNT_NOT_FOUND", "Parent account not found in organization."
            )
        if parent.account_type != account_type:
            raise AppError(
                422,
                "ACCOUNT_HIERARCHY_TYPE_MISMATCH",
                "Child account type must match parent account type.",
            )

    acct = Account(
        id=f"ACC-{uuid.uuid4().hex[:12].upper()}",
        org_id=org_id,
        code=clean_code,
        name=clean_name,
        account_type=account_type,
        parent_account_id=parent_account_id,
        is_control_account=is_control_account,
        is_postable=is_postable,
        normal_balance=resolved_normal,
        currency_restriction=currency_restriction.strip().upper() if currency_restriction else None,
        status="active",
    )
    session.add(acct)
    session.flush()
    _record_audit(
        session,
        org_id=org_id,
        actor_user_id=actor_user_id,
        event_type="account.created",
        entity_type="account",
        entity_id=acct.id,
        payload={"code": acct.code, "name": acct.name, "account_type": acct.account_type},
    )
    return acct


def update_account(
    session: Session,
    *,
    org_id: str,
    account_id: str,
    actor_user_id: str,
    name: str | None = None,
    parent_account_id: str | None = None,
    is_postable: bool | None = None,
    is_control_account: bool | None = None,
    currency_restriction: str | None = None,
    status: str | None = None,
) -> Account:
    acct = session.exec(
        select(Account).where(Account.org_id == org_id, Account.id == account_id)
    ).first()
    if acct is None:
        raise AppError(404, "ACCOUNT_NOT_FOUND", "Account not found.")
    if name is not None:
        clean = name.strip()
        if not clean:
            raise AppError(422, "INVALID_ACCOUNT", "Account name cannot be empty.")
        acct.name = clean
    if parent_account_id is not None:
        if parent_account_id == "":
            acct.parent_account_id = None
        else:
            if parent_account_id == acct.id:
                raise AppError(
                    422, "CIRCULAR_ACCOUNT_HIERARCHY", "Account cannot be its own parent."
                )
            # Walk up parent chain to reject cycles
            cursor_id: str | None = parent_account_id
            while cursor_id is not None:
                if cursor_id == acct.id:
                    raise AppError(
                        422, "CIRCULAR_ACCOUNT_HIERARCHY", "Circular account hierarchy detected."
                    )
                p = session.exec(
                    select(Account).where(Account.org_id == org_id, Account.id == cursor_id)
                ).first()
                if p is None:
                    raise AppError(404, "PARENT_ACCOUNT_NOT_FOUND", "Parent account not found.")
                if p.account_type != acct.account_type:
                    raise AppError(
                        422,
                        "ACCOUNT_HIERARCHY_TYPE_MISMATCH",
                        "Parent account type must match child account type.",
                    )
                cursor_id = p.parent_account_id
            acct.parent_account_id = parent_account_id
    if is_postable is not None:
        acct.is_postable = is_postable
    if is_control_account is not None:
        acct.is_control_account = is_control_account
    if currency_restriction is not None:
        acct.currency_restriction = currency_restriction.strip().upper() or None
    if status is not None:
        if status not in {"active", "archived"}:
            raise AppError(422, "INVALID_STATUS", "Account status must be active or archived.")
        acct.status = status
    acct.updated_at = _utc_now()
    session.add(acct)
    _record_audit(
        session,
        org_id=org_id,
        actor_user_id=actor_user_id,
        event_type="account.updated",
        entity_type="account",
        entity_id=acct.id,
        payload={"status": acct.status, "is_postable": acct.is_postable},
    )
    return acct


def delete_account(
    session: Session,
    *,
    org_id: str,
    account_id: str,
    actor_user_id: str,
) -> None:
    acct = session.exec(
        select(Account).where(Account.org_id == org_id, Account.id == account_id)
    ).first()
    if acct is None:
        raise AppError(404, "ACCOUNT_NOT_FOUND", "Account not found.")
    has_child = session.exec(
        select(Account.id).where(Account.org_id == org_id, Account.parent_account_id == account_id)
    ).first()
    if has_child is not None:
        raise AppError(409, "ACCOUNT_HAS_CHILDREN", "Cannot delete an account with child accounts.")
    has_lines = session.exec(
        select(JournalLine.id).where(
            JournalLine.org_id == org_id, JournalLine.account_id == account_id
        )
    ).first()
    if has_lines is not None:
        raise AppError(
            409,
            "ACCOUNT_IN_USE",
            "Cannot delete an account referenced by journal lines; archive it instead.",
        )
    session.delete(acct)
    _record_audit(
        session,
        org_id=org_id,
        actor_user_id=actor_user_id,
        event_type="account.deleted",
        entity_type="account",
        entity_id=account_id,
        payload={"code": acct.code},
    )


def create_fiscal_year_with_periods(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    name: str,
    start_date: date,
    end_date: date,
    auto_generate_monthly: bool = True,
    custom_periods: list[dict[str, Any]] | None = None,
) -> tuple[FiscalYear, list[AccountingPeriod]]:
    clean_name = name.strip()
    if not clean_name:
        raise AppError(422, "INVALID_FISCAL_YEAR", "Fiscal year name is required.")
    if start_date >= end_date:
        raise AppError(422, "INVALID_DATE_RANGE", "start_date must precede end_date.")

    dup_name = session.exec(
        select(FiscalYear).where(FiscalYear.org_id == org_id, FiscalYear.name == clean_name)
    ).first()
    if dup_name is not None:
        raise AppError(409, "DUPLICATE_FISCAL_YEAR", f"Fiscal year {clean_name} already exists.")

    overlapping_fy = session.exec(
        select(FiscalYear).where(
            FiscalYear.org_id == org_id,
            FiscalYear.start_date <= end_date,
            FiscalYear.end_date >= start_date,
        )
    ).first()
    if overlapping_fy is not None:
        raise AppError(
            409, "OVERLAPPING_FISCAL_YEAR", "Fiscal year overlaps an existing fiscal year."
        )

    fy = FiscalYear(
        id=f"FY-{uuid.uuid4().hex[:12].upper()}",
        org_id=org_id,
        name=clean_name,
        start_date=start_date,
        end_date=end_date,
        status="open",
    )
    session.add(fy)
    session.flush()

    periods_to_create: list[tuple[str, int, date, date]] = []
    if custom_periods:
        sorted_custom = sorted(custom_periods, key=lambda p: p["start_date"])
        for idx, cp in enumerate(sorted_custom, start=1):
            p_start: date = cp["start_date"]
            p_end: date = cp["end_date"]
            if p_start > p_end or p_start < start_date or p_end > end_date:
                raise AppError(
                    422, "INVALID_PERIOD_RANGE", "Period dates must lie within fiscal year."
                )
            if idx > 1 and p_start <= sorted_custom[idx - 2]["end_date"]:
                raise AppError(409, "OVERLAPPING_PERIOD", "Accounting periods cannot overlap.")
            periods_to_create.append((cp["name"].strip() or f"Period {idx}", idx, p_start, p_end))
    elif auto_generate_monthly:
        cur_y, cur_m = start_date.year, start_date.month
        idx = 1
        while True:
            month_start = date(cur_y, cur_m, 1)
            if month_start > end_date:
                break
            last_day = calendar.monthrange(cur_y, cur_m)[1]
            p_start = max(month_start, start_date)
            p_end = min(date(cur_y, cur_m, last_day), end_date)
            periods_to_create.append((p_start.strftime("%b %Y"), idx, p_start, p_end))
            idx += 1
            if cur_m == 12:
                cur_y += 1
                cur_m = 1
            else:
                cur_m += 1

    created_periods: list[AccountingPeriod] = []
    for p_name, p_num, p_start, p_end in periods_to_create:
        overlap = session.exec(
            select(AccountingPeriod).where(
                AccountingPeriod.org_id == org_id,
                AccountingPeriod.start_date <= p_end,
                AccountingPeriod.end_date >= p_start,
            )
        ).first()
        if overlap is not None:
            raise AppError(409, "OVERLAPPING_PERIOD", f"Period {p_name} overlaps existing period.")
        ap = AccountingPeriod(
            id=f"PER-{uuid.uuid4().hex[:12].upper()}",
            org_id=org_id,
            fiscal_year_id=fy.id,
            name=p_name,
            period_number=p_num,
            start_date=p_start,
            end_date=p_end,
            status="open",
        )
        session.add(ap)
        created_periods.append(ap)

    session.flush()
    _record_audit(
        session,
        org_id=org_id,
        actor_user_id=actor_user_id,
        event_type="fiscal_year.created",
        entity_type="fiscal_year",
        entity_id=fy.id,
        payload={"name": fy.name, "period_count": len(created_periods)},
    )
    return fy, created_periods


def transition_period_status(
    session: Session,
    *,
    org_id: str,
    period_id: str,
    actor_user_id: str,
    target_status: str,
    reason: str | None = None,
) -> AccountingPeriod:
    period = session.exec(
        select(AccountingPeriod)
        .where(AccountingPeriod.org_id == org_id, AccountingPeriod.id == period_id)
        .with_for_update()
    ).first()
    if period is None:
        raise AppError(404, "PERIOD_NOT_FOUND", "Accounting period not found.")

    if target_status == "closed":
        if period.status == "locked":
            raise AppError(409, "PERIOD_LOCKED", "Locked periods cannot be closed or reopened.")
        if period.status == "closed":
            return period
        period.status = "closed"
        period.closed_by_user_id = actor_user_id
        period.closed_at = _utc_now()
    elif target_status == "open":
        if period.status == "locked":
            raise AppError(409, "PERIOD_LOCKED", "Locked periods cannot be reopened.")
        period.status = "open"
        period.closed_by_user_id = None
        period.closed_at = None
    elif target_status == "locked":
        if period.status == "open":
            raise AppError(
                409, "PERIOD_MUST_BE_CLOSED_FIRST", "Close the period before locking it."
            )
        period.status = "locked"
    else:
        raise AppError(422, "INVALID_PERIOD_STATUS", f"Invalid period status: {target_status}")

    session.add(period)
    _record_audit(
        session,
        org_id=org_id,
        actor_user_id=actor_user_id,
        event_type=f"period.{target_status}",
        entity_type="accounting_period",
        entity_id=period.id,
        payload={"name": period.name, "reason": reason or ""},
    )
    return period


def _next_journal_number(session: Session, org_id: str) -> str:
    count = session.exec(
        select(func.count()).select_from(Journal).where(Journal.org_id == org_id)
    ).one()
    return f"JRN-{(int(count) + 1):05d}-{uuid.uuid4().hex[:4].upper()}"


def _validate_and_build_lines(
    session: Session,
    *,
    org_id: str,
    journal_id: str,
    currency: str,
    exchange_rate: Decimal,
    raw_lines: list[dict[str, Any]],
) -> tuple[list[JournalLine], int, int]:
    if not raw_lines or len(raw_lines) < 2:
        raise AppError(422, "INSUFFICIENT_LINES", "A journal entry requires at least two lines.")

    built: list[JournalLine] = []
    total_func_debit = 0
    total_func_credit = 0

    for idx, raw in enumerate(raw_lines, start=1):
        account_id = str(raw["account_id"])
        debit = int(raw.get("debit_paise", 0))
        credit = int(raw.get("credit_paise", 0))
        if debit < 0 or credit < 0:
            raise AppError(
                422, "NEGATIVE_LINE_AMOUNT", "Line debit and credit amounts cannot be negative."
            )
        if (debit > 0 and credit > 0) or (debit == 0 and credit == 0):
            raise AppError(
                422,
                "INVALID_LINE_DC",
                f"Line {idx} must have either a positive debit or credit, not both or zero.",
            )

        acct = session.exec(
            select(Account).where(Account.org_id == org_id, Account.id == account_id)
        ).first()
        if acct is None:
            raise AppError(
                404, "ACCOUNT_NOT_FOUND", f"Account {account_id} not found in organization."
            )
        if acct.status != "active":
            raise AppError(422, "ACCOUNT_ARCHIVED", f"Account {acct.code} is archived.")
        if not acct.is_postable:
            raise AppError(
                422, "ACCOUNT_NOT_POSTABLE", f"Account {acct.code} is a non-postable group account."
            )
        if acct.currency_restriction and acct.currency_restriction != currency:
            raise AppError(
                422,
                "CURRENCY_RESTRICTION_VIOLATION",
                f"Account {acct.code} is restricted to {acct.currency_restriction}.",
            )

        func_debit = convert_to_functional_paise(debit, exchange_rate) if debit > 0 else 0
        func_credit = convert_to_functional_paise(credit, exchange_rate) if credit > 0 else 0
        total_func_debit += func_debit
        total_func_credit += func_credit

        built.append(
            JournalLine(
                id=f"JLN-{uuid.uuid4().hex[:12].upper()}",
                org_id=org_id,
                journal_id=journal_id,
                line_number=idx,
                account_id=acct.id,
                debit_paise=debit,
                credit_paise=credit,
                transaction_currency=currency,
                functional_debit_paise=func_debit,
                functional_credit_paise=func_credit,
                description=str(raw.get("description") or "").strip(),
                vendor_id=raw.get("vendor_id"),
                customer_ref=raw.get("customer_ref"),
                cost_center=raw.get("cost_center"),
            )
        )

    return built, total_func_debit, total_func_credit


def create_draft_journal(
    session: Session,
    *,
    org_id: str,
    user_id: str,
    journal_type: str,
    transaction_date: date,
    period_id: str,
    description: str,
    currency: str = "INR",
    exchange_rate: Decimal = Decimal("1.000000"),
    lines: list[dict[str, Any]],
    source_type: str | None = None,
    source_id: str | None = None,
    idempotency_key: str | None = None,
) -> tuple[Journal, list[JournalLine]]:
    if journal_type not in VALID_JOURNAL_TYPES:
        raise AppError(422, "INVALID_JOURNAL_TYPE", f"Invalid journal_type: {journal_type}")
    clean_desc = description.strip()
    if not clean_desc:
        raise AppError(422, "MISSING_DESCRIPTION", "Journal description is required.")
    clean_currency = currency.strip().upper() or "INR"
    if exchange_rate <= Decimal("0"):
        raise AppError(422, "INVALID_EXCHANGE_RATE", "Exchange rate must be positive.")

    period = session.exec(
        select(AccountingPeriod).where(
            AccountingPeriod.org_id == org_id, AccountingPeriod.id == period_id
        )
    ).first()
    if period is None:
        raise AppError(404, "PERIOD_NOT_FOUND", "Accounting period not found.")
    if transaction_date < period.start_date or transaction_date > period.end_date:
        raise AppError(
            422,
            "DATE_OUTSIDE_PERIOD",
            f"Transaction date {transaction_date} is outside period {period.name}.",
        )

    journal_id = f"JRN-{uuid.uuid4().hex[:12].upper()}"
    journal = Journal(
        id=journal_id,
        org_id=org_id,
        journal_number=_next_journal_number(session, org_id),
        journal_type=journal_type,
        transaction_date=transaction_date,
        period_id=period.id,
        description=clean_desc,
        source_type=source_type,
        source_id=source_id,
        idempotency_key=idempotency_key,
        currency=clean_currency,
        exchange_rate=exchange_rate,
        status="draft",
        created_by_user_id=user_id,
    )
    session.add(journal)
    session.flush()

    built_lines, _, _ = _validate_and_build_lines(
        session,
        org_id=org_id,
        journal_id=journal.id,
        currency=clean_currency,
        exchange_rate=exchange_rate,
        raw_lines=lines,
    )
    for ln in built_lines:
        session.add(ln)
    session.flush()

    _record_audit(
        session,
        org_id=org_id,
        actor_user_id=user_id,
        event_type="journal.draft_created",
        entity_type="journal",
        entity_id=journal.id,
        payload={"journal_number": journal.journal_number, "line_count": len(built_lines)},
    )
    return journal, built_lines


def update_draft_journal(
    session: Session,
    *,
    org_id: str,
    journal_id: str,
    user_id: str,
    transaction_date: date | None = None,
    period_id: str | None = None,
    description: str | None = None,
    currency: str | None = None,
    exchange_rate: Decimal | None = None,
    lines: list[dict[str, Any]] | None = None,
) -> tuple[Journal, list[JournalLine]]:
    journal = session.exec(
        select(Journal).where(Journal.org_id == org_id, Journal.id == journal_id)
    ).first()
    if journal is None:
        raise AppError(404, "JOURNAL_NOT_FOUND", "Journal not found.")
    if journal.status != "draft":
        raise AppError(
            409,
            "JOURNAL_IMMUTABLE",
            "Posted or reversed journals are immutable; create a reversal journal instead.",
        )

    if description is not None:
        clean_desc = description.strip()
        if not clean_desc:
            raise AppError(422, "MISSING_DESCRIPTION", "Journal description cannot be empty.")
        journal.description = clean_desc
    if currency is not None:
        journal.currency = currency.strip().upper() or journal.currency
    if exchange_rate is not None:
        if exchange_rate <= Decimal("0"):
            raise AppError(422, "INVALID_EXCHANGE_RATE", "Exchange rate must be positive.")
        journal.exchange_rate = exchange_rate
    if period_id is not None:
        journal.period_id = period_id
    if transaction_date is not None:
        journal.transaction_date = transaction_date

    period = session.exec(
        select(AccountingPeriod).where(
            AccountingPeriod.org_id == org_id, AccountingPeriod.id == journal.period_id
        )
    ).first()
    if period is None:
        raise AppError(404, "PERIOD_NOT_FOUND", "Accounting period not found.")
    if journal.transaction_date < period.start_date or journal.transaction_date > period.end_date:
        raise AppError(
            422, "DATE_OUTSIDE_PERIOD", "Transaction date is outside the selected period."
        )

    if lines is not None:
        old_lines = session.exec(
            select(JournalLine).where(
                JournalLine.org_id == org_id, JournalLine.journal_id == journal.id
            )
        ).all()
        for old in old_lines:
            session.delete(old)
        session.flush()
        built_lines, _, _ = _validate_and_build_lines(
            session,
            org_id=org_id,
            journal_id=journal.id,
            currency=journal.currency,
            exchange_rate=journal.exchange_rate,
            raw_lines=lines,
        )
        for ln in built_lines:
            session.add(ln)
    else:
        built_lines = list(
            session.exec(
                select(JournalLine)
                .where(JournalLine.org_id == org_id, JournalLine.journal_id == journal.id)
                .order_by(JournalLine.line_number)
            ).all()
        )

    journal.updated_at = _utc_now()
    session.add(journal)
    session.flush()
    _record_audit(
        session,
        org_id=org_id,
        actor_user_id=user_id,
        event_type="journal.draft_updated",
        entity_type="journal",
        entity_id=journal.id,
        payload={"journal_number": journal.journal_number},
    )
    return journal, built_lines


def post_journal(
    session: Session,
    *,
    org_id: str,
    journal_id: str,
    posted_by_user_id: str,
    require_maker_checker: bool = False,
) -> tuple[Journal, list[JournalLine]]:
    journal = session.exec(
        select(Journal).where(Journal.org_id == org_id, Journal.id == journal_id).with_for_update()
    ).first()
    if journal is None:
        raise AppError(404, "JOURNAL_NOT_FOUND", "Journal not found.")

    if journal.idempotency_key:
        existing_idem = session.exec(
            select(PostingIdempotencyRecord).where(
                PostingIdempotencyRecord.org_id == org_id,
                PostingIdempotencyRecord.idempotency_key == journal.idempotency_key,
            )
        ).first()
        if existing_idem is not None:
            existing_j = session.exec(
                select(Journal).where(
                    Journal.org_id == org_id, Journal.id == existing_idem.journal_id
                )
            ).first()
            existing_lines = list(
                session.exec(
                    select(JournalLine)
                    .where(
                        JournalLine.org_id == org_id,
                        JournalLine.journal_id == existing_idem.journal_id,
                    )
                    .order_by(JournalLine.line_number)
                ).all()
            )
            if existing_j is not None:
                return existing_j, existing_lines

    if journal.status != "draft":
        raise AppError(409, "JOURNAL_ALREADY_POSTED", f"Journal is already {journal.status}.")

    if require_maker_checker and journal.created_by_user_id == posted_by_user_id:
        raise AppError(
            403,
            "MAKER_CHECKER_VIOLATION",
            "Maker-checker policy prohibits posting a journal you created.",
        )

    period = session.exec(
        select(AccountingPeriod)
        .where(AccountingPeriod.org_id == org_id, AccountingPeriod.id == journal.period_id)
        .with_for_update()
    ).first()
    if period is None:
        raise AppError(404, "PERIOD_NOT_FOUND", "Accounting period not found.")
    if period.status != "open":
        raise AppError(
            409,
            "PERIOD_NOT_OPEN",
            f"Cannot post into {period.status} accounting period {period.name}.",
        )
    if journal.transaction_date < period.start_date or journal.transaction_date > period.end_date:
        raise AppError(
            422, "DATE_OUTSIDE_PERIOD", "Transaction date is outside the accounting period."
        )

    lines = list(
        session.exec(
            select(JournalLine)
            .where(JournalLine.org_id == org_id, JournalLine.journal_id == journal.id)
            .order_by(JournalLine.line_number)
        ).all()
    )
    if len(lines) < 2:
        raise AppError(422, "INSUFFICIENT_LINES", "A posted journal requires at least two lines.")

    total_func_debit = 0
    total_func_credit = 0
    for ln in lines:
        acct = session.exec(
            select(Account).where(Account.org_id == org_id, Account.id == ln.account_id)
        ).first()
        if acct is None or acct.status != "active" or not acct.is_postable:
            raise AppError(
                422,
                "INVALID_POSTING_ACCOUNT",
                "Journal references an inactive or non-postable account.",
            )
        if acct.currency_restriction and acct.currency_restriction != journal.currency:
            raise AppError(
                422, "CURRENCY_RESTRICTION_VIOLATION", f"Account {acct.code} restricts currency."
            )
        ln.functional_debit_paise = (
            convert_to_functional_paise(ln.debit_paise, journal.exchange_rate)
            if ln.debit_paise > 0
            else 0
        )
        ln.functional_credit_paise = (
            convert_to_functional_paise(ln.credit_paise, journal.exchange_rate)
            if ln.credit_paise > 0
            else 0
        )
        total_func_debit += ln.functional_debit_paise
        total_func_credit += ln.functional_credit_paise
        session.add(ln)

    if total_func_debit <= 0 or total_func_debit != total_func_credit:
        raise AppError(
            422,
            "JOURNAL_UNBALANCED",
            f"Journal is unbalanced or zero (debits={total_func_debit}, "
            f"credits={total_func_credit}).",
        )

    journal.status = "posted"
    journal.posted_by_user_id = posted_by_user_id
    journal.posted_at = _utc_now()
    journal.updated_at = _utc_now()
    session.add(journal)
    session.flush()

    if journal.idempotency_key:
        session.add(
            PostingIdempotencyRecord(
                id=f"PID-{uuid.uuid4().hex[:12].upper()}",
                org_id=org_id,
                idempotency_key=journal.idempotency_key,
                source_type=journal.source_type or "manual",
                source_id=journal.source_id or journal.id,
                journal_id=journal.id,
            )
        )

    _record_audit(
        session,
        org_id=org_id,
        actor_user_id=posted_by_user_id,
        event_type="journal.posted",
        entity_type="journal",
        entity_id=journal.id,
        payload={
            "journal_number": journal.journal_number,
            "total_functional_paise": total_func_debit,
            "period_id": period.id,
        },
    )
    return journal, lines


def reverse_journal(
    session: Session,
    *,
    org_id: str,
    journal_id: str,
    actor_user_id: str,
    reversal_date: date,
    period_id: str,
    description: str | None = None,
) -> tuple[Journal, Journal]:
    original = session.exec(
        select(Journal).where(Journal.org_id == org_id, Journal.id == journal_id).with_for_update()
    ).first()
    if original is None:
        raise AppError(404, "JOURNAL_NOT_FOUND", "Journal not found.")
    if original.status == "draft":
        raise AppError(
            409, "CANNOT_REVERSE_DRAFT", "Draft journals cannot be reversed; edit or delete them."
        )
    if original.status == "reversed" or original.reversed_by_journal_id is not None:
        raise AppError(409, "JOURNAL_ALREADY_REVERSED", "Journal has already been reversed.")

    orig_lines = list(
        session.exec(
            select(JournalLine)
            .where(JournalLine.org_id == org_id, JournalLine.journal_id == original.id)
            .order_by(JournalLine.line_number)
        ).all()
    )
    swapped_lines = [
        {
            "account_id": ln.account_id,
            "debit_paise": ln.credit_paise,
            "credit_paise": ln.debit_paise,
            "description": f"Reversal: {ln.description}"
            if ln.description
            else f"Reversal of {original.journal_number}",
            "vendor_id": ln.vendor_id,
            "customer_ref": ln.customer_ref,
            "cost_center": ln.cost_center,
        }
        for ln in orig_lines
    ]

    rev_draft, _ = create_draft_journal(
        session,
        org_id=org_id,
        user_id=actor_user_id,
        journal_type="reversal",
        transaction_date=reversal_date,
        period_id=period_id,
        description=description or f"Reversal of {original.journal_number}: {original.description}",
        currency=original.currency,
        exchange_rate=original.exchange_rate,
        lines=swapped_lines,
        source_type="journal_reversal",
        source_id=original.id,
    )
    rev_draft.reversed_journal_id = original.id
    session.add(rev_draft)
    session.flush()

    rev_posted, _ = post_journal(
        session,
        org_id=org_id,
        journal_id=rev_draft.id,
        posted_by_user_id=actor_user_id,
        require_maker_checker=False,
    )

    original.status = "reversed"
    original.reversed_by_journal_id = rev_posted.id
    original.updated_at = _utc_now()
    session.add(original)
    session.flush()

    _record_audit(
        session,
        org_id=org_id,
        actor_user_id=actor_user_id,
        event_type="journal.reversed",
        entity_type="journal",
        entity_id=original.id,
        payload={"reversed_by_journal_id": rev_posted.id},
    )
    return original, rev_posted


def post_source_event(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    source_type: str,
    source_id: str,
    idempotency_key: str,
    transaction_date: date,
    period_id: str,
    description: str,
    lines: list[dict[str, Any]],
    currency: str = "INR",
    exchange_rate: Decimal = Decimal("1.000000"),
) -> tuple[Journal, list[JournalLine], bool]:
    """Reusable deterministic posting interface for future AP/AR modules."""
    existing = session.exec(
        select(PostingIdempotencyRecord).where(
            PostingIdempotencyRecord.org_id == org_id,
            PostingIdempotencyRecord.idempotency_key == idempotency_key,
        )
    ).first()
    if existing is not None:
        j = session.exec(
            select(Journal).where(Journal.org_id == org_id, Journal.id == existing.journal_id)
        ).one()
        j_lines = list(
            session.exec(
                select(JournalLine)
                .where(JournalLine.org_id == org_id, JournalLine.journal_id == j.id)
                .order_by(JournalLine.line_number)
            ).all()
        )
        return j, j_lines, True

    draft, _ = create_draft_journal(
        session,
        org_id=org_id,
        user_id=actor_user_id,
        journal_type="source_linked",
        transaction_date=transaction_date,
        period_id=period_id,
        description=description,
        currency=currency,
        exchange_rate=exchange_rate,
        lines=lines,
        source_type=source_type,
        source_id=source_id,
        idempotency_key=idempotency_key,
    )
    posted, posted_lines = post_journal(
        session,
        org_id=org_id,
        journal_id=draft.id,
        posted_by_user_id=actor_user_id,
        require_maker_checker=False,
    )
    return posted, posted_lines, False


def _signed_balance_delta(account_type: str, debit_paise: int, credit_paise: int) -> int:
    if account_type in {"asset", "expense"}:
        return debit_paise - credit_paise
    return credit_paise - debit_paise


def compute_general_ledger(
    session: Session,
    *,
    org_id: str,
    account_id: str,
    from_date: date | None = None,
    to_date: date | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    acct = session.exec(
        select(Account).where(Account.org_id == org_id, Account.id == account_id)
    ).first()
    if acct is None:
        raise AppError(404, "ACCOUNT_NOT_FOUND", "Account not found.")

    rows = session.exec(
        select(JournalLine, Journal)
        .join(
            Journal, (Journal.id == JournalLine.journal_id) & (Journal.org_id == JournalLine.org_id)
        )
        .where(
            JournalLine.org_id == org_id,
            JournalLine.account_id == account_id,
            Journal.status.in_(("posted", "reversed")),
        )
        .order_by(Journal.transaction_date, Journal.posted_at, JournalLine.line_number)
    ).all()

    opening_balance = 0
    period_entries: list[dict[str, Any]] = []
    running = 0

    for line, journal in rows:
        delta = _signed_balance_delta(
            acct.account_type, line.functional_debit_paise, line.functional_credit_paise
        )
        if from_date and journal.transaction_date < from_date:
            opening_balance += delta
            running += delta
            continue
        if to_date and journal.transaction_date > to_date:
            continue
        running += delta
        period_entries.append(
            {
                "line_id": line.id,
                "journal_id": journal.id,
                "journal_number": journal.journal_number,
                "journal_type": journal.journal_type,
                "journal_status": journal.status,
                "transaction_date": journal.transaction_date.isoformat(),
                "description": line.description or journal.description,
                "source_type": journal.source_type,
                "source_id": journal.source_id,
                "debit_paise": line.functional_debit_paise,
                "credit_paise": line.functional_credit_paise,
                "running_balance_paise": running,
            }
        )

    total_debits = sum(e["debit_paise"] for e in period_entries)
    total_credits = sum(e["credit_paise"] for e in period_entries)
    closing_balance = running
    total_count = len(period_entries)
    start_idx = max(0, (page - 1) * page_size)
    paginated = period_entries[start_idx : start_idx + page_size]

    return {
        "account": {
            "id": acct.id,
            "code": acct.code,
            "name": acct.name,
            "account_type": acct.account_type,
            "normal_balance": acct.normal_balance,
        },
        "opening_balance_paise": opening_balance,
        "period_debits_paise": total_debits,
        "period_credits_paise": total_credits,
        "closing_balance_paise": closing_balance,
        "total": total_count,
        "page": page,
        "page_size": page_size,
        "items": paginated,
    }


def compute_trial_balance(
    session: Session,
    *,
    org_id: str,
    period_id: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    if period_id:
        period = session.exec(
            select(AccountingPeriod).where(
                AccountingPeriod.org_id == org_id, AccountingPeriod.id == period_id
            )
        ).first()
        if period is None:
            raise AppError(404, "PERIOD_NOT_FOUND", "Accounting period not found.")
        from_date = period.start_date
        to_date = period.end_date

    accounts = list(
        session.exec(select(Account).where(Account.org_id == org_id).order_by(Account.code)).all()
    )
    rows = session.exec(
        select(JournalLine, Journal)
        .join(
            Journal, (Journal.id == JournalLine.journal_id) & (Journal.org_id == JournalLine.org_id)
        )
        .where(
            JournalLine.org_id == org_id,
            Journal.status.in_(("posted", "reversed")),
        )
    ).all()

    stats: dict[str, dict[str, int]] = {
        a.id: {"open_d": 0, "open_c": 0, "per_d": 0, "per_c": 0} for a in accounts
    }

    for line, journal in rows:
        bucket = stats.get(line.account_id)
        if bucket is None:
            continue
        if from_date and journal.transaction_date < from_date:
            bucket["open_d"] += line.functional_debit_paise
            bucket["open_c"] += line.functional_credit_paise
        elif to_date and journal.transaction_date > to_date:
            continue
        else:
            bucket["per_d"] += line.functional_debit_paise
            bucket["per_c"] += line.functional_credit_paise

    report_rows: list[dict[str, Any]] = []
    total_closing_debit = 0
    total_closing_credit = 0
    total_period_debit = 0
    total_period_credit = 0
    pl_income = 0
    pl_expense = 0
    bs_asset = 0
    bs_liability_equity = 0

    for acct in accounts:
        st = stats[acct.id]
        if st["open_d"] == 0 and st["open_c"] == 0 and st["per_d"] == 0 and st["per_c"] == 0:
            continue
        opening_net = st["open_d"] - st["open_c"]
        closing_net = (st["open_d"] + st["per_d"]) - (st["open_c"] + st["per_c"])
        closing_debit = closing_net if closing_net > 0 else 0
        closing_credit = -closing_net if closing_net < 0 else 0

        total_period_debit += st["per_d"]
        total_period_credit += st["per_c"]
        total_closing_debit += closing_debit
        total_closing_credit += closing_credit

        if acct.account_type == "income":
            pl_income += -closing_net
        elif acct.account_type == "expense":
            pl_expense += closing_net
        elif acct.account_type == "asset":
            bs_asset += closing_net
        elif acct.account_type in {"liability", "equity"}:
            bs_liability_equity += -closing_net

        report_rows.append(
            {
                "account_id": acct.id,
                "code": acct.code,
                "name": acct.name,
                "account_type": acct.account_type,
                "opening_balance_paise": opening_net,
                "period_debit_paise": st["per_d"],
                "period_credit_paise": st["per_c"],
                "closing_debit_paise": closing_debit,
                "closing_credit_paise": closing_credit,
            }
        )

    return {
        "from_date": from_date.isoformat() if from_date else None,
        "to_date": to_date.isoformat() if to_date else None,
        "rows": report_rows,
        "total_period_debit_paise": total_period_debit,
        "total_period_credit_paise": total_period_credit,
        "total_closing_debit_paise": total_closing_debit,
        "total_closing_credit_paise": total_closing_credit,
        "is_balanced": total_closing_debit == total_closing_credit,
        "summary": {
            "total_income_paise": pl_income,
            "total_expense_paise": pl_expense,
            "net_profit_paise": pl_income - pl_expense,
            "total_assets_paise": bs_asset,
            "total_liabilities_and_equity_paise": bs_liability_equity,
        },
    }
