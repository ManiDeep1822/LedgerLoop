from __future__ import annotations

import random
from datetime import date, timedelta

from sqlmodel import Session, select

from app.core.tenant import set_tenant_context
from app.models.entities import (
    AccountingPeriod,
    ApprovalDecision,
    Document,
    Invoice,
    Payable,
    PaymentBatch,
)
from app.services.approvals import decide_approval_step, submit_invoice_for_approval
from app.services.payables import post_approved_invoice_to_gl
from app.services.payments import (
    authorize_payment_batch,
    create_payment_batch,
    export_payment_batch_csv,
    record_settlement_evidence,
    submit_payment_batch,
)


def _period_for_date(periods: list[AccountingPeriod], dt: date) -> AccountingPeriod:
    for p in periods:
        if p.start_date <= dt <= p.end_date:
            return p
    return periods[0]


def ensure_payables_and_payments(
    session: Session,
    *,
    org_id: str,
    invoices: list[Invoice],
    periods: list[AccountingPeriod],
    clerk_user_id: str,
    checker_user_id: str,
    admin_user_id: str,
    target_batches: int,
    rng: random.Random,
) -> dict[str, object]:
    """Run approvals (>=800 decisions), AP GL posting, payment batches (~100), and allocations."""
    set_tenant_context(session, org_id)
    existing_payables = session.exec(select(Payable).where(Payable.org_id == org_id)).all()
    existing_batches = session.exec(select(PaymentBatch).where(PaymentBatch.org_id == org_id)).all()
    if (
        len(existing_payables) >= max(20, len(invoices) // 2)
        and len(existing_batches) >= target_batches
    ):
        return {"payables": existing_payables, "batches": existing_batches}

    payables: list[Payable] = list(existing_payables)
    existing_inv_ids = {p.invoice_id for p in payables}

    for idx, inv in enumerate(invoices, start=1):
        if (
            inv.id in existing_inv_ids
            or inv.exception_status == "open"
            or inv.approval_status != "not_submitted"
        ):
            continue
        # Leave ~10% in draft/awaiting_verification/pending_approval for realistic inbox queues
        if idx % 10 == 0:
            continue
        inst = submit_invoice_for_approval(
            session, org_id=org_id, invoice_id=inv.id, actor_user_id=clerk_user_id
        )
        if idx % 15 == 0:
            # Leave pending approval
            continue
        # Approve step(s) with distinct checker
        res = decide_approval_step(
            session,
            org_id=org_id,
            instance_id=inst.id,
            actor_user_id=checker_user_id,
            actor_role="AP_LEAD",
            decision="approved",
            comment="Verified PO/GRN and synthetic tax details [DEMO]",
        )
        if res.status == "pending":
            decide_approval_step(
                session,
                org_id=org_id,
                instance_id=inst.id,
                actor_user_id=admin_user_id,
                actor_role="CONTROLLER",
                decision="approved",
                comment="Final controller approval [DEMO]",
            )

        tx_dt = inv.invoice_date.date()
        period = _period_for_date(periods, tx_dt)
        payable, _ = post_approved_invoice_to_gl(
            session,
            org_id=org_id,
            invoice_id=inv.id,
            actor_user_id=checker_user_id,
            period_id=period.id,
            transaction_date=tx_dt,
            allow_synthetic_demo=True,
        )
        payables.append(payable)
        if idx % 60 == 0:
            session.commit()
            set_tenant_context(session, org_id)

    session.commit()
    set_tenant_context(session, org_id)

    # Group eligible payables into ~target_batches payment batches (2 passes)
    batches: list[PaymentBatch] = list(existing_batches)
    docs = session.exec(select(Document).where(Document.org_id == org_id).limit(50)).all()
    b_num = len(batches)
    for pass_num in (1, 2):
        eligible = [
            p
            for p in payables
            if p.outstanding_paise > 0 and p.status in ("open", "partially_paid")
        ]
        if not eligible:
            break
        per_batch = max(1, min(14, len(eligible) // max(1, target_batches // 2)))
        cursor = 0
        while b_num < target_batches and cursor < len(eligible):
            b_num += 1
            chunk = eligible[cursor : cursor + per_batch]
            cursor += per_batch
            items_payload = []
            for p_idx, p in enumerate(chunk):
                if pass_num == 1 and p_idx % 2 == 0 and p.outstanding_paise > 1000:
                    amt = max(100, p.outstanding_paise // 2)
                else:
                    amt = p.outstanding_paise
                items_payload.append({"payable_id": p.id, "amount_paise": amt})
            batch, batch_items = create_payment_batch(
                session,
                org_id=org_id,
                maker_user_id=clerk_user_id,
                currency="INR",
                items=items_payload,
            )
            batches.append(batch)
            if b_num > int(target_batches * 0.96):
                continue
            submit_payment_batch(
                session, org_id=org_id, batch_id=batch.id, actor_user_id=clerk_user_id
            )
            authorize_payment_batch(
                session, org_id=org_id, batch_id=batch.id, checker_user_id=checker_user_id
            )
            export_payment_batch_csv(
                session, org_id=org_id, batch_id=batch.id, actor_user_id=clerk_user_id
            )
            settle_dt = min(
                date(2026, 12, 16), chunk[0].due_date + timedelta(days=rng.randint(-3, 5))
            )
            if settle_dt < date(2026, 4, 1):
                settle_dt = date(2026, 4, 15)
            period = _period_for_date(periods, settle_dt)
            for it_idx, item in enumerate(batch_items, start=1):
                record_settlement_evidence(
                    session,
                    org_id=org_id,
                    batch_id=batch.id,
                    payment_item_id=item.id,
                    verifier_user_id=admin_user_id,
                    settlement_date=settle_dt,
                    utr_reference=f"UTRDEMO{b_num:04d}{it_idx:03d}",
                    confirmed_amount_paise=item.allocated_paise,
                    period_id=period.id,
                    status="verified",
                    evidence_note="Synthetic bank confirmation [DEMO]",
                    evidence_document_id=docs[(b_num - 1) % len(docs)].id if docs else None,
                    evidence_type="bank_confirmation" if docs else "utr_advice",
                )
            if b_num % 10 == 0:
                session.commit()
                set_tenant_context(session, org_id)

    session.commit()
    set_tenant_context(session, org_id)
    decisions_count = len(
        session.exec(select(ApprovalDecision).where(ApprovalDecision.org_id == org_id)).all()
    )
    return {"payables": payables, "batches": batches, "approval_decisions": decisions_count}
