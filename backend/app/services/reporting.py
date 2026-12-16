from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlmodel import Session, select

from app.core.errors import AppError
from app.models.entities import (
    Account,
    ApprovalInstance,
    ARInvoice,
    BankAccount,
    BankStatementLine,
    Customer,
    Invoice,
    Journal,
    JournalLine,
    Payable,
    Receivable,
    TaxCalculation,
    Vendor,
)

_Q2 = Decimal("0.01")


def _posted_lines_up_to(
    session: Session,
    org_id: str,
    as_of: date,
    from_date: date | None = None,
) -> list[tuple[JournalLine, Journal, Account]]:
    q = (
        select(JournalLine, Journal, Account)
        .join(Journal, Journal.id == JournalLine.journal_id)
        .join(Account, Account.id == JournalLine.account_id)
        .where(
            JournalLine.org_id == org_id,
            Journal.org_id == org_id,
            Account.org_id == org_id,
            Journal.status.in_(["posted", "reversed"]),
            Journal.transaction_date <= as_of,
        )
    )
    if from_date is not None:
        q = q.where(Journal.transaction_date >= from_date)
    return list(session.exec(q.order_by(Journal.transaction_date.asc())).all())


def _acct_net(acct_type: str, dr: int, cr: int) -> int:
    if acct_type in {"asset", "expense"}:
        return dr - cr
    return cr - dr


def compute_balance_sheet(
    session: Session,
    *,
    org_id: str,
    as_of: date,
    compare_as_of: date | None = None,
) -> dict[str, Any]:
    def _snapshot(target_date: date) -> dict[str, Any]:
        rows = _posted_lines_up_to(session, org_id, target_date)
        by_acct: dict[str, dict[str, Any]] = {}
        net_income = 0
        for jl, _j, acct in rows:
            if acct.account_type == "income":
                net_income += jl.functional_credit_paise - jl.functional_debit_paise
                continue
            if acct.account_type == "expense":
                net_income -= jl.functional_debit_paise - jl.functional_credit_paise
                continue
            entry = by_acct.setdefault(
                acct.id,
                {
                    "account_id": acct.id,
                    "code": acct.code,
                    "name": acct.name,
                    "account_type": acct.account_type,
                    "debit_paise": 0,
                    "credit_paise": 0,
                },
            )
            entry["debit_paise"] += jl.functional_debit_paise
            entry["credit_paise"] += jl.functional_credit_paise

        current_assets: list[dict[str, Any]] = []
        non_current_assets: list[dict[str, Any]] = []
        current_liabilities: list[dict[str, Any]] = []
        non_current_liabilities: list[dict[str, Any]] = []
        equity_items: list[dict[str, Any]] = []

        for item in sorted(by_acct.values(), key=lambda x: x["code"]):
            bal = _acct_net(item["account_type"], item["debit_paise"], item["credit_paise"])
            if bal == 0:
                continue
            rec = {
                "account_id": item["account_id"],
                "code": item["code"],
                "name": item["name"],
                "balance_paise": bal,
            }
            if item["account_type"] == "asset":
                if item["code"] < "1500":
                    current_assets.append(rec)
                else:
                    non_current_assets.append(rec)
            elif item["account_type"] == "liability":
                if item["code"] < "2500":
                    current_liabilities.append(rec)
                else:
                    non_current_liabilities.append(rec)
            elif item["account_type"] == "equity":
                equity_items.append(rec)

        if net_income != 0:
            equity_items.append(
                {
                    "account_id": "CURRENT_PERIOD_EARNINGS",
                    "code": "3999",
                    "name": "Current Period Net Profit / (Loss)",
                    "balance_paise": net_income,
                }
            )

        tot_ca = sum(x["balance_paise"] for x in current_assets)
        tot_nca = sum(x["balance_paise"] for x in non_current_assets)
        tot_assets = tot_ca + tot_nca
        tot_cl = sum(x["balance_paise"] for x in current_liabilities)
        tot_ncl = sum(x["balance_paise"] for x in non_current_liabilities)
        tot_liab = tot_cl + tot_ncl
        tot_eq = sum(x["balance_paise"] for x in equity_items)
        diff = tot_assets - (tot_liab + tot_eq)
        return {
            "as_of": target_date.isoformat(),
            "current_assets": current_assets,
            "non_current_assets": non_current_assets,
            "total_current_assets_paise": tot_ca,
            "total_non_current_assets_paise": tot_nca,
            "total_assets_paise": tot_assets,
            "current_liabilities": current_liabilities,
            "non_current_liabilities": non_current_liabilities,
            "total_current_liabilities_paise": tot_cl,
            "total_non_current_liabilities_paise": tot_ncl,
            "total_liabilities_paise": tot_liab,
            "equity": equity_items,
            "total_equity_paise": tot_eq,
            "total_liabilities_and_equity_paise": tot_liab + tot_eq,
            "equation_balanced": diff == 0,
            "equation_diff_paise": diff,
        }

    primary = _snapshot(as_of)
    comparative = _snapshot(compare_as_of) if compare_as_of else None
    return {
        "report": "balance_sheet",
        "accounting_policy": (
            "Accrual double-entry derived strictly from posted & reversed journals. "
            "Current-period P&L is computed dynamically to avoid double counting."
        ),
        "primary": primary,
        "comparative": comparative,
    }


def compute_profit_and_loss(
    session: Session,
    *,
    org_id: str,
    from_date: date,
    to_date: date,
    compare_from: date | None = None,
    compare_to: date | None = None,
) -> dict[str, Any]:
    def _pl(start: date, end: date) -> dict[str, Any]:
        rows = _posted_lines_up_to(session, org_id, end, from_date=start)
        by_acct: dict[str, dict[str, Any]] = {}
        for jl, _j, acct in rows:
            if acct.account_type not in {"income", "expense"}:
                continue
            e = by_acct.setdefault(
                acct.id,
                {
                    "account_id": acct.id,
                    "code": acct.code,
                    "name": acct.name,
                    "account_type": acct.account_type,
                    "debit_paise": 0,
                    "credit_paise": 0,
                },
            )
            e["debit_paise"] += jl.functional_debit_paise
            e["credit_paise"] += jl.functional_credit_paise

        rev_lines: list[dict[str, Any]] = []
        cogs_lines: list[dict[str, Any]] = []
        opex_lines: list[dict[str, Any]] = []
        fin_lines: list[dict[str, Any]] = []
        tax_lines: list[dict[str, Any]] = []

        for item in sorted(by_acct.values(), key=lambda x: x["code"]):
            amt = _acct_net(item["account_type"], item["debit_paise"], item["credit_paise"])
            if amt == 0:
                continue
            rec = {
                "account_id": item["account_id"],
                "code": item["code"],
                "name": item["name"],
                "amount_paise": amt,
            }
            if item["account_type"] == "income":
                rev_lines.append(rec)
            elif item["code"].startswith("51"):
                cogs_lines.append(rec)
            elif item["code"].startswith("55"):
                fin_lines.append(rec)
            elif item["code"].startswith("56"):
                tax_lines.append(rec)
            else:
                opex_lines.append(rec)

        tot_rev = sum(x["amount_paise"] for x in rev_lines)
        tot_cogs = sum(x["amount_paise"] for x in cogs_lines)
        gross_profit = tot_rev - tot_cogs
        tot_opex = sum(x["amount_paise"] for x in opex_lines)
        op_profit = gross_profit - tot_opex
        tot_fin = sum(x["amount_paise"] for x in fin_lines)
        tot_tax = sum(x["amount_paise"] for x in tax_lines)
        net_profit = op_profit - tot_fin - tot_tax
        return {
            "from_date": start.isoformat(),
            "to_date": end.isoformat(),
            "revenue": rev_lines,
            "total_revenue_paise": tot_rev,
            "direct_costs": cogs_lines,
            "total_direct_costs_paise": tot_cogs,
            "gross_profit_paise": gross_profit,
            "operating_expenses": opex_lines,
            "total_operating_expenses_paise": tot_opex,
            "operating_profit_paise": op_profit,
            "finance_costs": fin_lines,
            "total_finance_costs_paise": tot_fin,
            "tax_expense": tax_lines,
            "total_tax_expense_paise": tot_tax,
            "net_profit_paise": net_profit,
        }

    primary = _pl(from_date, to_date)
    comparative = _pl(compare_from, compare_to) if (compare_from and compare_to) else None
    return {
        "report": "profit_and_loss",
        "accounting_policy": (
            "Derived from posted & reversed income/expense journals only. "
            "Missing COGS, finance cost, or tax expense entries are never fabricated."
        ),
        "primary": primary,
        "comparative": comparative,
    }


def compute_cash_flow(
    session: Session,
    *,
    org_id: str,
    from_date: date,
    to_date: date,
) -> dict[str, Any]:
    accts = {a.id: a for a in session.exec(select(Account).where(Account.org_id == org_id)).all()}
    bank_gl_ids = {
        b.gl_account_id
        for b in session.exec(select(BankAccount).where(BankAccount.org_id == org_id)).all()
    }
    cash_ids = {
        aid
        for aid, a in accts.items()
        if a.code == "1100" or a.code.startswith("11") or aid in bank_gl_ids
    }

    all_rows = _posted_lines_up_to(session, org_id, to_date)
    opening_cash = 0
    by_journal: dict[str, tuple[Journal, list[JournalLine]]] = {}
    for jl, j, _acct in all_rows:
        if j.transaction_date < from_date:
            if jl.account_id in cash_ids:
                opening_cash += jl.functional_debit_paise - jl.functional_credit_paise
        else:
            bucket = by_journal.setdefault(j.id, (j, []))
            bucket[1].append(jl)

    operating: list[dict[str, Any]] = []
    investing: list[dict[str, Any]] = []
    financing: list[dict[str, Any]] = []
    unclassified: list[dict[str, Any]] = []
    excluded_internal_transfers = 0

    for j, lines in sorted(by_journal.values(), key=lambda x: x[0].transaction_date):
        cash_delta = sum(
            (ln.functional_debit_paise - ln.functional_credit_paise)
            for ln in lines
            if ln.account_id in cash_ids
        )
        non_cash_accts = [accts[ln.account_id] for ln in lines if ln.account_id not in cash_ids]
        if not any(ln.account_id in cash_ids for ln in lines):
            continue
        if not non_cash_accts:
            excluded_internal_transfers += sum(
                ln.functional_debit_paise for ln in lines if ln.account_id in cash_ids
            )
            continue

        item = {
            "journal_id": j.id,
            "journal_number": j.journal_number,
            "date": j.transaction_date.isoformat(),
            "description": j.description,
            "source_type": j.source_type,
            "cash_delta_paise": cash_delta,
        }
        codes = {a.code for a in non_cash_accts}
        if any(c.startswith(("12", "21", "22", "23", "4", "5")) for c in codes):
            operating.append(item)
        elif any(c.startswith(("15", "16", "17", "18", "19")) for c in codes):
            investing.append(item)
        elif any(c.startswith(("25", "26", "27", "28", "29", "3")) for c in codes):
            financing.append(item)
        else:
            unclassified.append(item)

    op_net = sum(x["cash_delta_paise"] for x in operating)
    inv_net = sum(x["cash_delta_paise"] for x in investing)
    fin_net = sum(x["cash_delta_paise"] for x in financing)
    unc_net = sum(x["cash_delta_paise"] for x in unclassified)
    net_move = op_net + inv_net + fin_net + unc_net
    closing_cash = opening_cash + net_move

    gl_cash = sum(
        (jl.functional_debit_paise - jl.functional_credit_paise)
        for jl, _j, _a in all_rows
        if jl.account_id in cash_ids
    )
    return {
        "report": "cash_flow_direct",
        "from_date": from_date.isoformat(),
        "to_date": to_date.isoformat(),
        "opening_cash_paise": opening_cash,
        "operating_activities": operating,
        "net_operating_paise": op_net,
        "investing_activities": investing,
        "net_investing_paise": inv_net,
        "financing_activities": financing,
        "net_financing_paise": fin_net,
        "unclassified_exceptions": unclassified,
        "net_unclassified_paise": unc_net,
        "excluded_internal_transfers_paise": excluded_internal_transfers,
        "net_cash_movement_paise": net_move,
        "closing_cash_paise": closing_cash,
        "gl_cash_balance_paise": gl_cash,
        "reconciles_with_gl": closing_cash == gl_cash,
    }


def compute_financial_ratios(
    session: Session,
    *,
    org_id: str,
    as_of: date,
    from_date: date,
    to_date: date,
) -> dict[str, Any]:
    bs = compute_balance_sheet(session, org_id=org_id, as_of=as_of)["primary"]
    pl = compute_profit_and_loss(session, org_id=org_id, from_date=from_date, to_date=to_date)[
        "primary"
    ]
    ca = bs["total_current_assets_paise"]
    cl = bs["total_current_liabilities_paise"]
    rev = pl["total_revenue_paise"]
    gp = pl["gross_profit_paise"]
    np = pl["net_profit_paise"]
    opex = pl["total_direct_costs_paise"] + pl["total_operating_expenses_paise"]

    # Quick assets = cash (11xx) + AR (12xx)
    quick_assets = sum(
        x["balance_paise"]
        for x in bs["current_assets"]
        if x["code"].startswith(("11", "12"))
    )
    ar_bal = sum(x["balance_paise"] for x in bs["current_assets"] if x["code"].startswith("12"))
    ap_bal = sum(
        x["balance_paise"] for x in bs["current_liabilities"] if x["code"].startswith("21")
    )
    days = max(1, (to_date - from_date).days + 1)

    def _ratio(num: int, den: int, mult: int = 1) -> dict[str, Any]:
        if den <= 0:
            return {"value": None, "status": "unavailable", "reason": "Denominator is zero"}
        val = (Decimal(num) * Decimal(mult) / Decimal(den)).quantize(_Q2, rounding=ROUND_HALF_UP)
        return {"value": float(val), "status": "available"}

    return {
        "as_of": as_of.isoformat(),
        "period": {
            "from_date": from_date.isoformat(),
            "to_date": to_date.isoformat(),
            "days": days,
        },
        "working_capital_paise": ca - cl,
        "current_ratio": {**_ratio(ca, cl), "formula": "Current Assets / Current Liabilities"},
        "quick_ratio": {
            **_ratio(quick_assets, cl),
            "formula": "(Cash + Accounts Receivable) / Current Liabilities",
        },
        "gross_profit_margin_pct": {
            **_ratio(gp, rev, 100),
            "formula": "(Gross Profit / Revenue) * 100",
        },
        "net_profit_margin_pct": {
            **_ratio(np, rev, 100),
            "formula": "(Net Profit / Revenue) * 100",
        },
        "dso_days": {
            **_ratio(ar_bal * days, rev),
            "formula": "(Accounts Receivable / Revenue) * Period Days",
        },
        "dpo_days": {
            **_ratio(ap_bal * days, opex),
            "formula": "(Accounts Payable / Direct + Operating Expenses) * Period Days",
        },
    }


def get_account_drilldown(
    session: Session,
    *,
    org_id: str,
    account_id: str,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    acct = session.exec(
        select(Account).where(Account.org_id == org_id, Account.id == account_id)
    ).first()
    if acct is None:
        raise AppError(404, "ACCOUNT_NOT_FOUND", "Account not found.")
    rows = _posted_lines_up_to(session, org_id, to_date or date.today(), from_date=from_date)
    items = [
        {
            "journal_id": j.id,
            "journal_number": j.journal_number,
            "transaction_date": j.transaction_date.isoformat(),
            "source_type": j.source_type,
            "source_id": j.source_id,
            "description": jl.description or j.description,
            "debit_paise": jl.functional_debit_paise,
            "credit_paise": jl.functional_credit_paise,
            "status": j.status,
        }
        for jl, j, a in rows
        if a.id == account_id
    ]
    return {"account": {"id": acct.id, "code": acct.code, "name": acct.name}, "items": items}


def compute_executive_dashboard(
    session: Session,
    *,
    org_id: str,
    from_date: date,
    to_date: date,
) -> dict[str, Any]:
    pl = compute_profit_and_loss(session, org_id=org_id, from_date=from_date, to_date=to_date)[
        "primary"
    ]
    cf = compute_cash_flow(session, org_id=org_id, from_date=from_date, to_date=to_date)

    payables = list(session.exec(select(Payable).where(Payable.org_id == org_id)).all())
    receivables = list(session.exec(select(Receivable).where(Receivable.org_id == org_id)).all())
    today = date.today()
    overdue_ap = sum(1 for p in payables if p.outstanding_paise > 0 and p.due_date < today)
    overdue_ar = sum(1 for r in receivables if r.outstanding_paise > 0 and r.due_date < today)

    pending_approvals = len(
        session.exec(
            select(ApprovalInstance).where(
                ApprovalInstance.org_id == org_id, ApprovalInstance.status == "pending"
            )
        ).all()
    )
    unmatched_bank = len(
        session.exec(
            select(BankStatementLine).where(
                BankStatementLine.org_id == org_id,
                BankStatementLine.recon_status.in_(
                    ["unmatched", "suggested_match", "partially_matched"]
                ),
            )
        ).all()
    )
    tax_exceptions = len(
        session.exec(
            select(TaxCalculation).where(
                TaxCalculation.org_id == org_id,
                TaxCalculation.status.in_(["unsupported", "pending_ca_review"]),
            )
        ).all()
    )

    vnd_names = {
        v.id: v.name for v in session.exec(select(Vendor).where(Vendor.org_id == org_id)).all()
    }
    cust_names = {
        c.id: c.legal_name
        for c in session.exec(select(Customer).where(Customer.org_id == org_id)).all()
    }

    ap_by_vendor: dict[str, int] = {}
    for p in payables:
        if p.outstanding_paise > 0:
            ap_by_vendor[p.vendor_id] = ap_by_vendor.get(p.vendor_id, 0) + p.outstanding_paise
    ar_by_cust: dict[str, int] = {}
    for r in receivables:
        if r.outstanding_paise > 0:
            ar_by_cust[r.customer_id] = ar_by_cust.get(r.customer_id, 0) + r.outstanding_paise

    # Cash inflow/outflow trend by month from posted cash lines
    all_cash_lines = [
        (jl, j)
        for jl, j, a in _posted_lines_up_to(session, org_id, to_date, from_date=from_date)
        if a.code == "1100" or a.code.startswith("11")
    ]
    monthly: dict[str, dict[str, int]] = {}
    for jl, j in all_cash_lines:
        ym = j.transaction_date.strftime("%Y-%m")
        m = monthly.setdefault(ym, {"inflow_paise": 0, "outflow_paise": 0})
        m["inflow_paise"] += jl.functional_debit_paise
        m["outflow_paise"] += jl.functional_credit_paise

    has_records = bool(
        pl["total_revenue_paise"]
        or pl["total_operating_expenses_paise"]
        or payables
        or receivables
        or cf["closing_cash_paise"]
    )
    # Check AP/AR invoice counts
    ap_inv_count = len(session.exec(select(Invoice).where(Invoice.org_id == org_id)).all())
    ar_inv_count = len(session.exec(select(ARInvoice).where(ARInvoice.org_id == org_id)).all())

    return {
        "has_records": has_records or ap_inv_count > 0 or ar_inv_count > 0,
        "period": {"from_date": from_date.isoformat(), "to_date": to_date.isoformat()},
        "kpis": {
            "revenue_paise": pl["total_revenue_paise"],
            "expenses_paise": pl["total_direct_costs_paise"] + pl["total_operating_expenses_paise"],
            "net_profit_paise": pl["net_profit_paise"],
            "cash_balance_paise": cf["closing_cash_paise"],
            "outstanding_payables_paise": sum(p.outstanding_paise for p in payables),
            "outstanding_receivables_paise": sum(r.outstanding_paise for r in receivables),
            "overdue_ap_count": overdue_ap,
            "overdue_ar_count": overdue_ar,
            "pending_approvals_count": pending_approvals,
            "unmatched_bank_lines_count": unmatched_bank,
            "tax_exceptions_count": tax_exceptions,
        },
        "cash_trends": [
            {"month": k, **v} for k, v in sorted(monthly.items())
        ],
        "vendor_concentration": [
            {"vendor_id": vid, "vendor_name": vnd_names.get(vid, vid), "outstanding_paise": amt}
            for vid, amt in sorted(ap_by_vendor.items(), key=lambda x: x[1], reverse=True)[:5]
        ],
        "customer_concentration": [
            {
                "customer_id": cid,
                "customer_name": cust_names.get(cid, cid),
                "outstanding_paise": amt,
            }
            for cid, amt in sorted(ar_by_cust.items(), key=lambda x: x[1], reverse=True)[:5]
        ],
    }
