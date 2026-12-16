from __future__ import annotations

import random
from datetime import date, timedelta

from sqlmodel import Session, select

from app.core.tenant import set_tenant_context
from app.models.entities import AccountingPeriod, ARInvoice, Customer, CustomerReceipt, Receivable
from app.services.receivables import (
    approve_ar_invoice,
    create_ar_credit_note_or_writeoff,
    create_ar_invoice,
    recognize_ar_invoice_revenue,
    record_customer_receipt,
    reverse_customer_receipt,
)

MONTH_DAYS = [(4, 30), (5, 31), (6, 30), (7, 31), (8, 31), (9, 30), (10, 31), (11, 30), (12, 16)]


def _pick_date(rng: random.Random, uci_profile: dict) -> date:
    m_weights = uci_profile.get("monthly_row_counts", {})
    weights = [float(m_weights.get(str(m), 35000)) for m, _ in MONTH_DAYS]
    m, max_d = rng.choices(MONTH_DAYS, weights=weights, k=1)[0]
    return date(2026, m, rng.randint(1, max_d))


def _period_for_date(periods: list[AccountingPeriod], dt: date) -> AccountingPeriod:
    for p in periods:
        if p.start_date <= dt <= p.end_date:
            return p
    return periods[0]


def ensure_receivables(
    session: Session,
    *,
    org_id: str,
    customers: list[Customer],
    skus: list[dict],
    uci_profile: dict,
    periods: list[AccountingPeriod],
    clerk_user_id: str,
    checker_user_id: str,
    inv_target: int,
    receipt_target: int,
    rng: random.Random,
) -> dict[str, object]:
    """Generate ~1,500 customer invoices and ~1,200 receipts via deterministic AR services."""
    set_tenant_context(session, org_id)
    existing_invs = session.exec(select(ARInvoice).where(ARInvoice.org_id == org_id)).all()
    existing_rcpts = session.exec(
        select(CustomerReceipt).where(CustomerReceipt.org_id == org_id)
    ).all()
    if len(existing_invs) >= inv_target and len(existing_rcpts) >= receipt_target:
        recs = session.exec(select(Receivable).where(Receivable.org_id == org_id)).all()
        return {"ar_invoices": existing_invs, "receivables": recs, "receipts": existing_rcpts}

    ar_invs: list[ARInvoice] = list(existing_invs)
    receivables: list[Receivable] = []

    for idx in range(len(existing_invs) + 1, inv_target + 1):
        cust = rng.choice(customers)
        inv_dt = _pick_date(rng, uci_profile)
        due_dt = inv_dt + timedelta(days=cust.payment_terms_days)
        chosen = rng.sample(skus, k=rng.choice([2, 3, 4]))
        items = [
            {
                "description": s["description"],
                "quantity": rng.choice([3, 5, 10, 15, 20]),
                "unit_price_paise": int(s["base_price_paise"] * rng.uniform(1.15, 1.35)),
                "discount_paise": 0,
            }
            for s in chosen
        ]
        ar_inv = create_ar_invoice(
            session,
            org_id=org_id,
            actor_user_id=clerk_user_id,
            customer_id=cust.id,
            invoice_number=f"SAL/26-27/{idx:05d}",
            invoice_date=inv_dt,
            due_date=due_dt,
            items=items,
            currency="INR",
            hsn_sac_code=chosen[0]["hsn_sac"],
            place_of_supply_state=cust.gstin[:2] if cust.gstin else "36",
            override_credit_limit=True,
        )
        ar_invs.append(ar_inv)

        # Leave ~5% in draft/approved for UI queues
        if idx % 20 == 0:
            continue
        approve_ar_invoice(
            session, org_id=org_id, ar_invoice_id=ar_inv.id, approver_user_id=checker_user_id
        )
        if idx % 30 == 0:
            continue
        period = _period_for_date(periods, inv_dt)
        recognize_ar_invoice_revenue(
            session,
            org_id=org_id,
            ar_invoice_id=ar_inv.id,
            actor_user_id=checker_user_id,
            period_id=period.id,
            transaction_date=inv_dt,
            allow_synthetic_demo=True,
        )
        if idx % 80 == 0:
            session.commit()
            set_tenant_context(session, org_id)

    session.commit()
    set_tenant_context(session, org_id)

    receivables = session.exec(select(Receivable).where(Receivable.org_id == org_id)).all()

    receipts: list[CustomerReceipt] = list(existing_rcpts)
    r_idx = len(receipts)
    for rec in receivables:
        if r_idx >= receipt_target:
            break
        if rec.outstanding_paise <= 0:
            continue
        r_idx += 1
        rcpt_dt = min(date(2026, 12, 16), rec.due_date + timedelta(days=rng.randint(-5, 14)))
        if rcpt_dt < date(2026, 4, 1):
            rcpt_dt = date(2026, 4, 20)
        period = _period_for_date(periods, rcpt_dt)

        # Mix: partial (20%), unapplied advance (5%), overpayment (3%), full (72%)
        is_adv = r_idx % 20 == 0
        if is_adv:
            amt = rng.randint(25_000_00, 120_000_00)
            allocs = None
        elif r_idx % 5 == 0 and rec.outstanding_paise > 2000:
            amt = rec.outstanding_paise // 2
            allocs = [{"receivable_id": rec.id, "allocated_paise": amt}]
        elif r_idx % 33 == 0:
            extra = 15_000_00
            amt = rec.outstanding_paise + extra
            allocs = [{"receivable_id": rec.id, "allocated_paise": rec.outstanding_paise}]
        else:
            amt = rec.outstanding_paise
            allocs = [{"receivable_id": rec.id, "allocated_paise": amt}]

        rcpt = record_customer_receipt(
            session,
            org_id=org_id,
            actor_user_id=clerk_user_id,
            customer_id=rec.customer_id,
            receipt_number=f"RCPT/26-27/{r_idx:05d}",
            receipt_date=rcpt_dt,
            amount_paise=amt,
            period_id=period.id,
            currency="INR",
            payment_method="neft" if r_idx % 2 == 0 else "rtgs",
            reference=f"CUSTPAY-{r_idx:05d}",
            utr_reference=f"UTRRC{r_idx:07d}",
            allocations=allocs,
            is_advance=is_adv,
            idempotency_key=f"demo-rcpt-{r_idx:05d}",
        )
        receipts.append(rcpt)

        # ~1.5% receipt reversals
        if r_idx % 65 == 0:
            rev_dt = min(date(2026, 12, 16), rcpt_dt + timedelta(days=2))
            reverse_customer_receipt(
                session,
                org_id=org_id,
                receipt_id=rcpt.id,
                actor_user_id=checker_user_id,
                reversal_date=rev_dt,
                period_id=_period_for_date(periods, rev_dt).id,
                reason="Cheque/NEFT return — synthetic demo reversal",
            )

        if r_idx % 80 == 0:
            session.commit()
            set_tenant_context(session, org_id)

    # Credit notes & write-offs on remaining open receivables (~1.5% of receivables)
    open_recs = [r for r in receivables if r.outstanding_paise > 5000]
    for w_idx, rec in enumerate(open_recs[: min(15, len(open_recs))], start=1):
        tx_dt = min(date(2026, 12, 16), rec.due_date + timedelta(days=5))
        if tx_dt < date(2026, 4, 1):
            tx_dt = date(2026, 5, 1)
        kind = "write_off" if w_idx % 3 == 0 else "credit_note"
        create_ar_credit_note_or_writeoff(
            session,
            org_id=org_id,
            actor_user_id=checker_user_id,
            receivable_id=rec.id,
            note_number=f"ARCN/26-27/{w_idx:04d}",
            note_type=kind,
            amount_paise=min(rec.outstanding_paise, max(1000, rec.outstanding_paise // 4)),
            tax_paise=0,
            reason=f"Synthetic {kind.replace('_', ' ')} adjustment [DEMO]",
            period_id=_period_for_date(periods, tx_dt).id,
            txn_date=tx_dt,
        )

    session.commit()
    set_tenant_context(session, org_id)
    return {"ar_invoices": ar_invs, "receivables": receivables, "receipts": receipts}
