from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func
from sqlmodel import Session, select

from app.models.entities import Account, Journal, JournalLine, Payable, Receivable
from app.services.reporting import compute_balance_sheet, compute_cash_flow


def run_integrity_checks(session: Session, *, org_id: str) -> dict[str, Any]:
    """Read-only deterministic financial integrity checks for an organization."""
    today = date.today()
    start_of_year = date(today.year, 1, 1)

    # 1. Posted journals must have SUM(debit_paise) == SUM(credit_paise)
    unbalanced_journals: list[str] = []
    posted_journals = session.exec(
        select(Journal).where(
            Journal.org_id == org_id,
            Journal.status.in_(["posted", "reversed"]),
        )
    ).all()
    for j in posted_journals:
        sums = session.exec(
            select(
                func.coalesce(func.sum(JournalLine.debit_paise), 0),
                func.coalesce(func.sum(JournalLine.credit_paise), 0),
            ).where(JournalLine.org_id == org_id, JournalLine.journal_id == j.id)
        ).one()
        if int(sums[0]) != int(sums[1]):
            unbalanced_journals.append(j.id)

    # 2. Balance sheet equation
    bs = compute_balance_sheet(session, org_id=org_id, as_of=today)
    bs_balanced = bool(bs["primary"]["equation_balanced"])

    # 3. Cash flow GL reconciliation
    cf = compute_cash_flow(session, org_id=org_id, from_date=start_of_year, to_date=today)
    cf_reconciled = bool(cf["reconciles_with_gl"])

    # 4. AP subledger vs GL 2100
    ap_subledger = sum(
        int(p.outstanding_paise)
        for p in session.exec(select(Payable).where(Payable.org_id == org_id)).all()
    )
    ap_acct = session.exec(
        select(Account).where(Account.org_id == org_id, Account.code == "2100")
    ).first()
    ap_gl = 0
    if ap_acct:
        ap_sums = session.exec(
            select(
                func.coalesce(func.sum(JournalLine.credit_paise), 0),
                func.coalesce(func.sum(JournalLine.debit_paise), 0),
            )
            .join(Journal, Journal.id == JournalLine.journal_id)
            .where(
                JournalLine.org_id == org_id,
                JournalLine.account_id == ap_acct.id,
                Journal.status.in_(["posted", "reversed"]),
            )
        ).one()
        ap_gl = int(ap_sums[0]) - int(ap_sums[1])

    # 5. AR subledger vs GL 1200
    ar_subledger = sum(
        int(r.outstanding_paise)
        for r in session.exec(select(Receivable).where(Receivable.org_id == org_id)).all()
    )
    ar_acct = session.exec(
        select(Account).where(Account.org_id == org_id, Account.code == "1200")
    ).first()
    ar_gl = 0
    if ar_acct:
        ar_sums = session.exec(
            select(
                func.coalesce(func.sum(JournalLine.debit_paise), 0),
                func.coalesce(func.sum(JournalLine.credit_paise), 0),
            )
            .join(Journal, Journal.id == JournalLine.journal_id)
            .where(
                JournalLine.org_id == org_id,
                JournalLine.account_id == ar_acct.id,
                Journal.status.in_(["posted", "reversed"]),
            )
        ).one()
        ar_gl = int(ar_sums[0]) - int(ar_sums[1])

    checks = {
        "posted_journals_balanced": len(unbalanced_journals) == 0,
        "balance_sheet_equation_balanced": bs_balanced,
        "cash_flow_gl_reconciled": cf_reconciled,
        "ap_subledger_matches_gl": ap_subledger == ap_gl,
        "ar_subledger_matches_gl": ar_subledger == ar_gl,
    }
    return {
        "org_id": org_id,
        "checked_at": datetime.now(UTC).isoformat(),
        "all_passed": all(checks.values()),
        "checks": checks,
        "details": {
            "posted_journal_count": len(posted_journals),
            "unbalanced_journal_ids": unbalanced_journals,
            "ap_subledger_paise": ap_subledger,
            "ap_gl_paise": ap_gl,
            "ar_subledger_paise": ar_subledger,
            "ar_gl_paise": ar_gl,
        },
    }
