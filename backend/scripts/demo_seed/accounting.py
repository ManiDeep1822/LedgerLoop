from __future__ import annotations

import random
from datetime import date

from sqlmodel import Session, select

from app.core.tenant import set_tenant_context
from app.models.entities import Account, AccountingPeriod, Journal
from app.services.accounting import create_draft_journal, post_journal, reverse_journal


def _period_for_date(periods: list[AccountingPeriod], dt: date) -> AccountingPeriod:
    for p in periods:
        if p.start_date <= dt <= p.end_date:
            return p
    return periods[0]


def ensure_opening_and_operational_journals(
    session: Session,
    *,
    org_id: str,
    accounts: dict[str, Account],
    periods: list[AccountingPeriod],
    clerk_user_id: str,
    checker_user_id: str,
    op_journal_count: int,
    rng: random.Random,
) -> int:
    """Post balanced FY 2026-27 opening journal plus realistic monthly OpEx & reversal journals."""
    set_tenant_context(session, org_id)
    existing = session.exec(select(Journal).where(Journal.org_id == org_id)).all()
    if any(j.journal_type == "opening_balance" for j in existing):
        return len(existing)

    apr_period = _period_for_date(periods, date(2026, 4, 1))
    # Opening Net Assets & Equity = ₹2.75 Cr (₹3.75 Cr assets - ₹1.00 Cr term loan)
    opening_lines = [
        {
            "account_id": accounts["1100"].id,
            "debit_paise": 2_500_000_000,
            "credit_paise": 0,
            "description": "Opening Cash & Bank Balance",
        },
        {
            "account_id": accounts["1500"].id,
            "debit_paise": 850_000_000,
            "credit_paise": 0,
            "description": "Warehouse Racking & Equipment",
        },
        {
            "account_id": accounts["1510"].id,
            "debit_paise": 250_000_000,
            "credit_paise": 0,
            "description": "IT Hardware & Scanners",
        },
        {
            "account_id": accounts["1450"].id,
            "debit_paise": 150_000_000,
            "credit_paise": 0,
            "description": "Warehouse Security Deposits",
        },
        {
            "account_id": accounts["3300"].id,
            "debit_paise": 0,
            "credit_paise": 1_000_000_000,
            "description": "Paid-up Share Capital",
        },
        {
            "account_id": accounts["3100"].id,
            "debit_paise": 0,
            "credit_paise": 1_750_000_000,
            "description": "Retained Earnings & Reserves",
        },
        {
            "account_id": accounts["2500"].id,
            "debit_paise": 0,
            "credit_paise": 1_000_000_000,
            "description": "Working Capital Term Loan",
        },
    ]
    ob_draft, _ = create_draft_journal(
        session,
        org_id=org_id,
        user_id=clerk_user_id,
        transaction_date=date(2026, 4, 1),
        period_id=apr_period.id,
        description="FY 2026-27 Opening Balances — Acme Distribution Pvt. Ltd. [DEMO]",
        journal_type="opening_balance",
        currency="INR",
        lines=opening_lines,
        idempotency_key=f"demo-opening-fy2627-{org_id}",
    )
    post_journal(
        session,
        org_id=org_id,
        journal_id=ob_draft.id,
        posted_by_user_id=checker_user_id,
        require_maker_checker=True,
    )

    # Monthly operating expenses (~₹13.9L/month -> ~₹1.18 Cr YTD across Apr-Dec 2026)
    opex_categories = [
        ("5230", "Warehouse & Branch Rent", 70_000_00),
        ("5240", "Staff & Operations Salaries", 185_000_00),
        ("5250", "Electricity & Power Utilities", 16_000_00),
        ("5260", "Internet & Cloud Telecom", 6_500_00),
        ("5210", "Office Supplies & Stationery", 11_000_00),
        ("5270", "Transit & Warehouse Insurance", 8_500_00),
        ("5280", "Repairs & Equipment Maintenance", 10_000_00),
        ("5330", "Audit, Legal & Advisory Fees", 15_000_00),
        ("5310", "Local Delivery & Logistics", 21_000_00),
        ("5400", "Bank & NEFT/RTGS Charges", 2_000_00),
    ]
    posted_count = 1
    for idx in range(1, op_journal_count + 1):
        month = 4 + ((idx - 1) % 9)
        day = 1 + ((idx * 3) % (15 if month == 12 else 28))
        tx_dt = date(2026, month, day)
        period = _period_for_date(periods, tx_dt)
        c1, d1, base1 = opex_categories[(idx - 1) % len(opex_categories)]
        c2, d2, base2 = opex_categories[idx % len(opex_categories)]
        c3, d3, base3 = opex_categories[(idx + 1) % len(opex_categories)]
        amt1 = int(base1 * rng.uniform(0.85, 1.15) * 0.4)
        amt2 = int(base2 * rng.uniform(0.85, 1.15) * 0.4)
        amt3 = int(base3 * rng.uniform(0.85, 1.15) * 0.4)
        total = amt1 + amt2 + amt3
        j, _ = create_draft_journal(
            session,
            org_id=org_id,
            user_id=clerk_user_id,
            transaction_date=tx_dt,
            period_id=period.id,
            description=f"Operating expense batch #{idx} ({d1}, {d2}, {d3}) [DEMO]",
            journal_type="manual",
            currency="INR",
            lines=[
                {
                    "account_id": accounts[c1].id,
                    "debit_paise": amt1,
                    "credit_paise": 0,
                    "description": d1,
                },
                {
                    "account_id": accounts[c2].id,
                    "debit_paise": amt2,
                    "credit_paise": 0,
                    "description": d2,
                },
                {
                    "account_id": accounts[c3].id,
                    "debit_paise": amt3,
                    "credit_paise": 0,
                    "description": d3,
                },
                {
                    "account_id": accounts["1100"].id,
                    "debit_paise": 0,
                    "credit_paise": total,
                    "description": "Bank payment — OpEx",
                },
            ],
            idempotency_key=f"demo-op-jrn-{org_id}-{idx:05d}",
        )
        posted, _ = post_journal(
            session,
            org_id=org_id,
            journal_id=j.id,
            posted_by_user_id=checker_user_id,
            require_maker_checker=True,
        )
        posted_count += 1
        if idx % 20 == 0:
            rev_dt = date(2026, month, min(28 if month != 12 else 16, day + 1))
            reverse_journal(
                session,
                org_id=org_id,
                journal_id=posted.id,
                actor_user_id=checker_user_id,
                reversal_date=rev_dt,
                period_id=_period_for_date(periods, rev_dt).id,
                description=f"Reversal of expense accrual #{idx} [DEMO]",
            )
            posted_count += 1
        if idx % 50 == 0:
            session.commit()
            set_tenant_context(session, org_id)

    session.commit()
    set_tenant_context(session, org_id)
    return posted_count
