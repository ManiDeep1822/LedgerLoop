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
    """Post balanced FY 2026-27 opening journal plus operational overhead & reversal journals."""
    set_tenant_context(session, org_id)
    existing = session.exec(select(Journal).where(Journal.org_id == org_id)).all()
    if any(j.journal_type == "opening_balance" for j in existing):
        return len(existing)

    apr_period = _period_for_date(periods, date(2026, 4, 1))
    opening_lines = [
        {
            "account_id": accounts["1101"].id,
            "debit_paise": 450_000_000,
            "credit_paise": 0,
            "description": "Opening balance — HDFC HYD",
        },
        {
            "account_id": accounts["1102"].id,
            "debit_paise": 250_000_000,
            "credit_paise": 0,
            "description": "Opening balance — ICICI BLR",
        },
        {
            "account_id": accounts["1103"].id,
            "debit_paise": 200_000_000,
            "credit_paise": 0,
            "description": "Opening balance — Axis Payouts",
        },
        {
            "account_id": accounts["1104"].id,
            "debit_paise": 100_000_000,
            "credit_paise": 0,
            "description": "Opening balance — SBI Escrow",
        },
        {
            "account_id": accounts["1300"].id,
            "debit_paise": 1_500_000_000,
            "credit_paise": 0,
            "description": "Opening inventory",
        },
        {
            "account_id": accounts["1500"].id,
            "debit_paise": 400_000_000,
            "credit_paise": 0,
            "description": "Warehouse equipment",
        },
        {
            "account_id": accounts["3100"].id,
            "debit_paise": 0,
            "credit_paise": 1_000_000_000,
            "description": "Paid-up share capital",
        },
        {
            "account_id": accounts["3200"].id,
            "debit_paise": 0,
            "credit_paise": 1_400_000_000,
            "description": "Retained earnings",
        },
        {
            "account_id": accounts["2500"].id,
            "debit_paise": 0,
            "credit_paise": 500_000_000,
            "description": "Working capital term loan",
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
        idempotency_key="demo-opening-fy2627",
    )
    post_journal(
        session,
        org_id=org_id,
        journal_id=ob_draft.id,
        posted_by_user_id=checker_user_id,
        require_maker_checker=True,
    )

    # Operational expense & branch overhead journals (4 lines each to build rich GL depth)
    exp_codes = ["5210", "5220", "5310", "5320", "5330", "5110", "5120", "5130", "5140"]
    bank_codes = ["1101", "1103"]
    posted_ids: list[str] = []

    for idx in range(1, op_journal_count + 1):
        month = 4 + ((idx - 1) % 9)
        day = 1 + ((idx * 3) % (15 if month == 12 else 28))
        tx_dt = date(2026, month, day)
        period = _period_for_date(periods, tx_dt)
        amt1 = rng.randint(15_000_00, 95_000_00)
        amt2 = rng.randint(10_000_00, 60_000_00)
        amt3 = rng.randint(5_000_00, 40_000_00)
        total = amt1 + amt2 + amt3
        c1, c2, c3 = rng.sample(exp_codes, k=3)
        b_code = bank_codes[idx % len(bank_codes)]
        j, _ = create_draft_journal(
            session,
            org_id=org_id,
            user_id=clerk_user_id,
            transaction_date=tx_dt,
            period_id=period.id,
            description=f"Monthly branch overhead & logistics allocation #{idx} [DEMO]",
            journal_type="manual",
            currency="INR",
            lines=[
                {
                    "account_id": accounts[c1].id,
                    "debit_paise": amt1,
                    "credit_paise": 0,
                    "description": f"Branch allocation {c1}",
                },
                {
                    "account_id": accounts[c2].id,
                    "debit_paise": amt2,
                    "credit_paise": 0,
                    "description": f"Branch allocation {c2}",
                },
                {
                    "account_id": accounts[c3].id,
                    "debit_paise": amt3,
                    "credit_paise": 0,
                    "description": f"Branch allocation {c3}",
                },
                {
                    "account_id": accounts[b_code].id,
                    "debit_paise": 0,
                    "credit_paise": total,
                    "description": f"Disbursement {b_code}",
                },
            ],
            idempotency_key=f"demo-op-jrn-{idx:05d}",
        )
        posted, _ = post_journal(
            session,
            org_id=org_id,
            journal_id=j.id,
            posted_by_user_id=checker_user_id,
            require_maker_checker=True,
        )
        posted_ids.append(posted.id)

        # Reverse ~5% of operational journals via linked reversal entries
        if idx % 20 == 0:
            rev_dt = date(2026, month, min(28 if month != 12 else 16, day + 1))
            rev_p = _period_for_date(periods, rev_dt)
            reverse_journal(
                session,
                org_id=org_id,
                journal_id=posted.id,
                actor_user_id=checker_user_id,
                reversal_date=rev_dt,
                period_id=rev_p.id,
                description=f"Reversal of overhead accrual #{idx} [DEMO]",
            )

        if idx % 50 == 0:
            session.commit()
            set_tenant_context(session, org_id)

    session.commit()
    set_tenant_context(session, org_id)
    return len(posted_ids) + 1
