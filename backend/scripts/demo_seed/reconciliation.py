from __future__ import annotations

from datetime import date

from sqlmodel import Session, select

from app.core.tenant import set_tenant_context
from app.models.entities import AccountingPeriod, BankAccount, ReconciliationMatch
from app.services import reconciliation as recon_svc
from app.services.reconciliation import confirm_reconciliation_match, run_reconciliation_matching


def ensure_reconciliation(
    session: Session,
    *,
    org_id: str,
    bank_accounts: list[BankAccount],
    periods: list[AccountingPeriod],
    checker_user_id: str,
) -> int:
    """Run deterministic reconciliation matching without duplicating posted journals."""
    set_tenant_context(session, org_id)
    existing = session.exec(
        select(ReconciliationMatch).where(ReconciliationMatch.org_id == org_id)
    ).all()
    if len(existing) >= 100:
        return len(existing)

    dec_period = periods[-1]
    for p in periods:
        if p.start_date <= date(2026, 12, 16) <= p.end_date:
            dec_period = p
            break

    # Avoid 3,500+ external Hindsight HTTP calls during bulk reconciliation seeding
    orig_recall = recon_svc.recall_reconciliation_precedents
    orig_retain = recon_svc._retain_reconciliation_learning
    recon_svc.recall_reconciliation_precedents = lambda *a, **kw: []
    recon_svc._retain_reconciliation_learning = lambda *a, **kw: None
    try:
        total_matches = 0
        for ba in bank_accounts:
            res = run_reconciliation_matching(
                session, org_id=org_id, bank_account_id=ba.id, actor_user_id=checker_user_id
            )
            matches = res.get("matches", [])
            # Confirm up to 95% of matches, leaving ~5% in suggested/ambiguous review state
            confirm_limit = max(0, int(len(matches) * 0.95))
            for idx, m in enumerate(matches[:confirm_limit], start=1):
                if m.status == "suggested":
                    confirm_reconciliation_match(
                        session,
                        org_id=org_id,
                        match_id=m.id,
                        actor_user_id=checker_user_id,
                        period_id=dec_period.id,
                    )
                if idx % 100 == 0:
                    session.commit()
                    set_tenant_context(session, org_id)
            total_matches += len(matches)
            session.commit()
            set_tenant_context(session, org_id)
    finally:
        recon_svc.recall_reconciliation_precedents = orig_recall
        recon_svc._retain_reconciliation_learning = orig_retain

    return len(
        session.exec(select(ReconciliationMatch).where(ReconciliationMatch.org_id == org_id)).all()
    )
