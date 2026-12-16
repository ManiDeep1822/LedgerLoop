from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.errors import AppError
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import (
    Account,
    AuditEvent,
    BankAccount,
    BankStatement,
    BankStatementLine,
    CustomerReceipt,
    PaymentBatch,
    PaymentItem,
    ReconciliationAllocation,
    ReconciliationDecision,
    ReconciliationMatch,
    SettlementEvidence,
)
from app.services.accounting import post_source_event, reverse_journal
from app.services.memory import get_tenant_bank_id


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _sanitize_for_ai(text: str) -> str:
    """Strip long account numbers (8+ digits) and PAN-like tokens before sending to Hindsight."""
    cleaned = re.sub(r"\b\d{8,18}\b", "[ACCT-REDACTED]", text)
    cleaned = re.sub(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", "[PAN-REDACTED]", cleaned)
    return cleaned[:240]


def _audit(
    session: Session,
    org_id: str,
    actor_user_id: str,
    event_type: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any],
) -> None:
    session.add(
        AuditEvent(
            id=f"AUD-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            actor=actor_user_id,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            payload_json=payload,
        )
    )


def recall_reconciliation_precedents(
    session: Session,
    *,
    org_id: str,
    description: str,
    amount_paise: int,
) -> list[dict[str, Any]]:
    """Query tenant-isolated Hindsight bank for verified matching precedents (advisory only)."""
    adapter = HindsightAdapter(get_settings())
    if not adapter.is_configured:
        return []
    bank_id = get_tenant_bank_id(session, org_id)
    query = (
        f"Bank reconciliation precedent for '{_sanitize_for_ai(description)}' "
        f"amount {amount_paise} paise"
    )
    try:
        res = adapter.recall_for_exception(
            bank_id=bank_id,
            query=query,
            vendor_id="bank_recon",
            exception_type="bank_reconciliation",
            current_policy_version="erp-f-v1",
        )
        return [
            {
                "memory_id": it.memory_id,
                "content": it.reason,
                "score": getattr(it, "score", 1.0),
                "metadata": {
                    "source_case_id": it.source_case_id,
                    "policy_version": it.policy_version,
                },
            }
            for it in res.items[:3]
        ]
    except Exception:
        return []
    finally:
        adapter.close()


def _retain_reconciliation_learning(
    session: Session,
    *,
    org_id: str,
    match: ReconciliationMatch,
    line: BankStatementLine | None,
    action: str,
    reason: str,
    actor_user_id: str,
) -> str | None:
    adapter = HindsightAdapter(get_settings())
    if not adapter.is_configured:
        return None
    bank_id = get_tenant_bank_id(session, org_id)
    desc = _sanitize_for_ai(line.description) if line else "Multi-line match"
    amt = (line.credit_paise or line.debit_paise) if line else match.total_statement_paise
    content = (
        f"Verified Bank Reconciliation {action.upper()} | Match {match.id} | "
        f"Type {match.match_type} | Category {match.match_category} | "
        f"Description: {desc} | Amount: {amt} paise | Reason: {_sanitize_for_ai(reason)}"
    )
    try:
        adapter.bootstrap_bank(bank_id)
        res = adapter.retain_resolution(
            bank_id=bank_id,
            document_id=f"recon-{match.id}-{action}",
            content=content,
            tags=[
                "vendor:bank_recon",
                "type:bank_reconciliation",
                f"recon:{action}",
                f"match_type:{match.match_type}",
            ],
            metadata={
                "match_id": match.id,
                "action": action,
                "match_category": match.match_category,
                "actor_user_id": actor_user_id,
            },
            retain_async=False,
        )
        if res.success:
            return res.operation_id or f"HS-{match.id}"
        return None
    except Exception:
        return None
    finally:
        adapter.close()


def _line_amount(line: BankStatementLine) -> int:
    return line.credit_paise if line.credit_paise > 0 else line.debit_paise


def _target_already_posted(
    session: Session, org_id: str, target_type: str, target_id: str
) -> tuple[bool, str | None]:
    if target_type == "customer_receipt":
        rcpt = session.exec(
            select(CustomerReceipt).where(
                CustomerReceipt.org_id == org_id, CustomerReceipt.id == target_id
            )
        ).first()
        if rcpt is None:
            raise AppError(404, "RECEIPT_NOT_FOUND", f"Customer receipt {target_id} not found.")
        return (rcpt.journal_id is not None), rcpt.journal_id
    if target_type == "payment_item":
        ev = session.exec(
            select(SettlementEvidence).where(
                SettlementEvidence.org_id == org_id,
                SettlementEvidence.payment_item_id == target_id,
                SettlementEvidence.status == "verified",
            )
        ).first()
        if ev is not None:
            return (ev.journal_id is not None), ev.journal_id
        return False, None
    return False, None


def run_reconciliation_matching(
    session: Session,
    *,
    org_id: str,
    bank_account_id: str,
    actor_user_id: str,
    statement_id: str | None = None,
    date_tolerance_days: int = 5,
    amount_tolerance_paise: int = 0,
) -> dict[str, Any]:
    stmt_q = select(BankStatementLine).where(
        BankStatementLine.org_id == org_id,
        BankStatementLine.bank_account_id == bank_account_id,
        BankStatementLine.recon_status.in_(["unmatched", "partially_matched"]),
    )
    if statement_id:
        stmt_q = stmt_q.where(BankStatementLine.statement_id == statement_id)
    lines = list(session.exec(stmt_q.order_by(BankStatementLine.txn_date.asc())).all())

    receipts = list(
        session.exec(
            select(CustomerReceipt).where(
                CustomerReceipt.org_id == org_id, CustomerReceipt.status == "posted"
            )
        ).all()
    )
    payment_items = list(
        session.exec(
            select(PaymentItem).where(
                PaymentItem.org_id == org_id,
                PaymentItem.status.in_(["exported", "settlement_pending", "settled"]),
            )
        ).all()
    )
    ev_by_item = {
        ev.payment_item_id: ev
        for ev in session.exec(
            select(SettlementEvidence).where(
                SettlementEvidence.org_id == org_id, SettlementEvidence.status == "verified"
            )
        ).all()
    }

    suggestions: list[dict[str, Any]] = []
    for ln in lines:
        line_amt = _line_amount(ln) - ln.matched_paise
        if line_amt <= 0:
            continue
        is_credit = ln.credit_paise > 0
        scored: list[tuple[Decimal, str, str, int, str]] = []

        if is_credit:
            for rc in receipts:
                diff = abs(rc.amount_paise - line_amt)
                days = abs((ln.txn_date - rc.receipt_date).days)
                score = Decimal("0")
                reasons: list[str] = []
                if ln.utr and rc.utr_reference and ln.utr.upper() == rc.utr_reference.upper():
                    score += Decimal("0.60")
                    reasons.append("UTR exact match")
                if rc.reference and (
                    rc.reference.upper() in ln.reference.upper()
                    or rc.reference.upper() in ln.description.upper()
                ):
                    score += Decimal("0.25")
                    reasons.append("Reference match")
                if diff == 0:
                    score += Decimal("0.30")
                    reasons.append("Exact amount")
                elif diff <= amount_tolerance_paise:
                    score += Decimal("0.15")
                    reasons.append("Within amount tolerance")
                if days <= date_tolerance_days:
                    score += Decimal("0.10")
                    reasons.append(f"Date within {days}d")
                if score >= Decimal("0.40"):
                    scored.append(
                        (
                            min(Decimal("1.0000"), score),
                            "customer_receipt",
                            rc.id,
                            min(line_amt, rc.amount_paise),
                            "; ".join(reasons),
                        )
                    )
        else:
            for pi in payment_items:
                diff = abs(pi.allocated_paise - line_amt)
                ev = ev_by_item.get(pi.id)
                ref_date = ev.settlement_date if ev else ln.txn_date
                days = abs((ln.txn_date - ref_date).days)
                score = Decimal("0")
                reasons = []
                if ln.utr and ev and ev.utr_reference.upper() == ln.utr.upper():
                    score += Decimal("0.60")
                    reasons.append("UTR exact match")
                if pi.payment_reference.upper() in (
                    ln.reference.upper() + " " + ln.description.upper()
                ):
                    score += Decimal("0.35")
                    reasons.append("Payment reference match")
                if diff == 0:
                    score += Decimal("0.30")
                    reasons.append("Exact amount")
                elif diff <= amount_tolerance_paise:
                    score += Decimal("0.15")
                    reasons.append("Within amount tolerance")
                if days <= date_tolerance_days:
                    score += Decimal("0.10")
                    reasons.append(f"Date within {days}d")
                if score >= Decimal("0.40"):
                    scored.append(
                        (
                            min(Decimal("1.0000"), score),
                            "payment_item",
                            pi.id,
                            min(line_amt, pi.allocated_paise),
                            "; ".join(reasons),
                        )
                    )

        scored.sort(key=lambda x: x[0], reverse=True)
        precedents = recall_reconciliation_precedents(
            session, org_id=org_id, description=ln.description, amount_paise=line_amt
        )
        hindsight_mem_id = precedents[0]["memory_id"] if precedents else None

        if not scored:
            continue

        top_score, t_type, t_id, alloc_amt, reason_str = scored[0]
        ambiguous = len(scored) > 1 and (scored[0][0] - scored[1][0]) < Decimal("0.15")
        if ambiguous:
            reason_str = f"Ambiguous ({len(scored)} candidates): {reason_str}"
        if precedents:
            reason_str += f" | Hindsight precedent: {precedents[0]['content'][:100]}"

        already_posted, _ = _target_already_posted(session, org_id, t_type, t_id)
        idem = f"sug-{ln.id}-{t_type}-{t_id}"
        existing_m = session.exec(
            select(ReconciliationMatch).where(
                ReconciliationMatch.org_id == org_id,
                ReconciliationMatch.idempotency_key == idem,
            )
        ).first()
        if existing_m is not None:
            suggestions.append(
                {
                    "match_id": existing_m.id,
                    "statement_line_id": ln.id,
                    "status": existing_m.status,
                    "ambiguous": ambiguous,
                }
            )
            continue

        match = ReconciliationMatch(
            id=f"RMAT-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            bank_account_id=bank_account_id,
            match_type="partial" if alloc_amt < line_amt else "one_to_one",
            match_category="existing_posted_txn" if already_posted else "unrecorded_settlement",
            status="suggested",
            confidence_score=top_score,
            total_statement_paise=alloc_amt,
            total_ledger_paise=alloc_amt,
            variance_paise=line_amt - alloc_amt,
            explanation=reason_str,
            hindsight_memory_id=hindsight_mem_id,
            idempotency_key=idem,
        )
        session.add(match)
        session.flush()
        session.add(
            ReconciliationAllocation(
                id=f"RAL2-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                match_id=match.id,
                statement_line_id=ln.id,
                target_type=t_type,
                target_id=t_id,
                allocated_paise=alloc_amt,
                status="active",
            )
        )
        ln.recon_status = "suggested_match"
        session.add(ln)
        suggestions.append(
            {
                "match_id": match.id,
                "statement_line_id": ln.id,
                "target_type": t_type,
                "target_id": t_id,
                "confidence_score": str(top_score),
                "ambiguous": ambiguous,
                "hindsight_memory_id": hindsight_mem_id,
            }
        )

    session.flush()
    return {"suggestions_created": len(suggestions), "items": suggestions}


def create_manual_reconciliation_match(
    session: Session,
    *,
    org_id: str,
    bank_account_id: str,
    actor_user_id: str,
    match_type: str,
    allocations: list[dict[str, Any]],
    explanation: str = "",
    hindsight_memory_id: str | None = None,
) -> ReconciliationMatch:
    if not allocations:
        raise AppError(422, "EMPTY_ALLOCATIONS", "At least one allocation is required.")
    if match_type not in {"one_to_one", "one_to_many", "many_to_one", "partial", "bank_adjustment"}:
        raise AppError(422, "INVALID_MATCH_TYPE", "Invalid reconciliation match type.")

    total_alloc = sum(int(a["allocated_paise"]) for a in allocations)
    if total_alloc <= 0:
        raise AppError(422, "INVALID_AMOUNT", "Allocated amount must be positive.")

    # Check if all targets are already posted or if bank_adjustment
    is_adj = any(a["target_type"] in {"bank_fee", "internal_transfer"} for a in allocations)
    all_posted = True
    for a in allocations:
        if a["target_type"] in {"payment_item", "customer_receipt"}:
            posted, _ = _target_already_posted(session, org_id, a["target_type"], a["target_id"])
            if not posted:
                all_posted = False

    category = (
        "bank_adjustment"
        if is_adj
        else ("existing_posted_txn" if all_posted else "unrecorded_settlement")
    )
    idem = f"man-{uuid.uuid4().hex[:12]}"
    match = ReconciliationMatch(
        id=f"RMAT-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        bank_account_id=bank_account_id,
        match_type=match_type,
        match_category=category,
        status="suggested",
        confidence_score=Decimal("1.0000"),
        total_statement_paise=total_alloc,
        total_ledger_paise=total_alloc,
        variance_paise=0,
        explanation=explanation or f"Manual {match_type} match",
        hindsight_memory_id=hindsight_memory_id,
        idempotency_key=idem,
    )
    session.add(match)
    session.flush()
    for a in allocations:
        session.add(
            ReconciliationAllocation(
                id=f"RAL2-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                match_id=match.id,
                statement_line_id=a["statement_line_id"],
                target_type=a["target_type"],
                target_id=a["target_id"],
                allocated_paise=int(a["allocated_paise"]),
                status="active",
            )
        )
    _audit(
        session,
        org_id,
        actor_user_id,
        "reconciliation_match_created",
        "reconciliation_match",
        match.id,
        {"match_type": match_type, "total_paise": total_alloc},
    )
    session.flush()
    return match


def confirm_reconciliation_match(
    session: Session,
    *,
    org_id: str,
    match_id: str,
    actor_user_id: str,
    period_id: str | None = None,
    reason: str = "Confirmed by authorized reviewer",
) -> ReconciliationMatch:
    match = session.exec(
        select(ReconciliationMatch)
        .where(ReconciliationMatch.org_id == org_id, ReconciliationMatch.id == match_id)
        .with_for_update()
    ).first()
    if match is None:
        raise AppError(404, "MATCH_NOT_FOUND", "Reconciliation match not found.")
    if match.status == "confirmed":
        raise AppError(409, "ALREADY_CONFIRMED", "Reconciliation match is already confirmed.")
    if match.status in {"rejected", "unmatched", "reversed"}:
        raise AppError(409, "INVALID_MATCH_STATE", f"Cannot confirm match in state {match.status}.")

    allocs = list(
        session.exec(
            select(ReconciliationAllocation).where(
                ReconciliationAllocation.org_id == org_id,
                ReconciliationAllocation.match_id == match.id,
                ReconciliationAllocation.status == "active",
            )
        ).all()
    )
    if not allocs:
        raise AppError(422, "NO_ACTIVE_ALLOCATIONS", "Match has no active allocations.")

    # Lock statement lines & prevent cumulative over-allocation
    line_ids = sorted({a.statement_line_id for a in allocs})
    line_map: dict[str, BankStatementLine] = {}
    for lid in line_ids:
        ln = session.exec(
            select(BankStatementLine)
            .where(BankStatementLine.org_id == org_id, BankStatementLine.id == lid)
            .with_for_update()
        ).one()
        line_map[lid] = ln

    by_line_alloc: dict[str, int] = {}
    for a in allocs:
        by_line_alloc[a.statement_line_id] = (
            by_line_alloc.get(a.statement_line_id, 0) + a.allocated_paise
        )
    for lid, add_amt in by_line_alloc.items():
        ln = line_map[lid]
        total_line = _line_amount(ln)
        if ln.matched_paise + add_amt > total_line:
            raise AppError(
                409,
                "OVER_ALLOCATION",
                f"Line {lid} remaining {total_line - ln.matched_paise} < requested {add_amt}.",
            )

    # Duplicate-accounting check & authorized posting for unrecorded/bank_fee only
    created_journal_id: str | None = None
    if match.match_category == "bank_adjustment":
        if not period_id:
            raise AppError(422, "PERIOD_REQUIRED", "period_id required to post bank adjustment.")
        accts = {
            a.code: a for a in session.exec(select(Account).where(Account.org_id == org_id)).all()
        }
        bank_acct = accts.get("1100")
        fee_acct = accts.get("5400")
        if not bank_acct or not fee_acct:
            raise AppError(422, "MISSING_COA_ACCOUNTS", "Accounts 1100 and 5400 required.")
        first_line = line_map[allocs[0].statement_line_id]
        jrn, _, _ = post_source_event(
            session,
            org_id=org_id,
            actor_user_id=actor_user_id,
            source_type="bank_reconciliation_adjustment",
            source_id=match.id,
            idempotency_key=f"recon-adj-{match.id}",
            transaction_date=first_line.txn_date,
            period_id=period_id,
            description=f"Bank fee / adjustment ({first_line.description[:80]})",
            lines=[
                {
                    "account_id": fee_acct.id,
                    "debit_paise": match.total_statement_paise,
                    "credit_paise": 0,
                    "description": "Bank charges",
                },
                {
                    "account_id": bank_acct.id,
                    "debit_paise": 0,
                    "credit_paise": match.total_statement_paise,
                    "description": "Bank debit",
                },
            ],
            currency=first_line.currency,
        )
        created_journal_id = jrn.id
    elif match.match_category == "unrecorded_settlement":
        # Check again under lock in case it was posted meanwhile
        for a in allocs:
            already, _ = _target_already_posted(session, org_id, a.target_type, a.target_id)
            if already:
                match.match_category = "existing_posted_txn"
            elif a.target_type == "payment_item":
                if not period_id:
                    raise AppError(
                        422,
                        "PERIOD_REQUIRED",
                        "period_id required to settle unrecorded payment item.",
                    )
                pi = session.exec(
                    select(PaymentItem).where(
                        PaymentItem.org_id == org_id, PaymentItem.id == a.target_id
                    )
                ).one()
                batch = session.exec(
                    select(PaymentBatch).where(
                        PaymentBatch.org_id == org_id, PaymentBatch.id == pi.batch_id
                    )
                ).one()
                if batch.status in {"exported", "settlement_pending", "partially_settled"}:
                    from app.services.payments import record_settlement_evidence

                    ln = line_map[a.statement_line_id]
                    ev = record_settlement_evidence(
                        session,
                        org_id=org_id,
                        batch_id=batch.id,
                        payment_item_id=pi.id,
                        verifier_user_id=actor_user_id,
                        settlement_date=ln.txn_date,
                        utr_reference=ln.utr or f"RECON-{ln.id[-8:]}",
                        confirmed_amount_paise=a.allocated_paise,
                        period_id=period_id,
                        status="verified",
                        evidence_note=f"Matched bank statement line {ln.id}",
                        evidence_type="statement_line",
                    )
                    created_journal_id = ev.journal_id
    # For existing_posted_txn: DO NOT create a second journal!

    for lid, add_amt in by_line_alloc.items():
        ln = line_map[lid]
        ln.matched_paise += add_amt
        ln.recon_status = (
            "confirmed" if ln.matched_paise >= _line_amount(ln) else "partially_matched"
        )
        session.add(ln)

    match.status = "confirmed"
    match.journal_id = created_journal_id
    match.confirmed_by_user_id = actor_user_id
    match.confirmed_at = _utc_now()
    session.add(match)

    hs_id = _retain_reconciliation_learning(
        session,
        org_id=org_id,
        match=match,
        line=line_map[allocs[0].statement_line_id],
        action="confirm",
        reason=reason,
        actor_user_id=actor_user_id,
    )
    if hs_id and not match.hindsight_memory_id:
        match.hindsight_memory_id = hs_id
        session.add(match)

    session.add(
        ReconciliationDecision(
            id=f"RDEC-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            match_id=match.id,
            statement_line_id=allocs[0].statement_line_id,
            action="confirm",
            reason=reason,
            hindsight_retained=bool(hs_id),
            actor_user_id=actor_user_id,
        )
    )
    _audit(
        session,
        org_id,
        actor_user_id,
        "reconciliation_confirmed",
        "reconciliation_match",
        match.id,
        {
            "match_category": match.match_category,
            "journal_id": created_journal_id,
            "duplicate_journal_prevented": match.match_category == "existing_posted_txn",
        },
    )
    session.flush()
    return match


def reject_reconciliation_match(
    session: Session,
    *,
    org_id: str,
    match_id: str,
    actor_user_id: str,
    reason: str = "Rejected by reviewer",
) -> ReconciliationMatch:
    match = session.exec(
        select(ReconciliationMatch)
        .where(ReconciliationMatch.org_id == org_id, ReconciliationMatch.id == match_id)
        .with_for_update()
    ).first()
    if match is None:
        raise AppError(404, "MATCH_NOT_FOUND", "Reconciliation match not found.")
    if match.status != "suggested":
        raise AppError(409, "CANNOT_REJECT", "Only suggested matches can be rejected.")

    allocs = list(
        session.exec(
            select(ReconciliationAllocation).where(
                ReconciliationAllocation.org_id == org_id,
                ReconciliationAllocation.match_id == match.id,
            )
        ).all()
    )
    first_line: BankStatementLine | None = None
    for a in allocs:
        a.status = "unmatched"
        session.add(a)
        ln = session.exec(
            select(BankStatementLine).where(
                BankStatementLine.org_id == org_id, BankStatementLine.id == a.statement_line_id
            )
        ).first()
        if ln:
            if first_line is None:
                first_line = ln
            if ln.matched_paise == 0:
                ln.recon_status = "unmatched"
                session.add(ln)

    match.status = "rejected"
    session.add(match)
    hs_id = _retain_reconciliation_learning(
        session,
        org_id=org_id,
        match=match,
        line=first_line,
        action="reject",
        reason=reason,
        actor_user_id=actor_user_id,
    )
    session.add(
        ReconciliationDecision(
            id=f"RDEC-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            match_id=match.id,
            statement_line_id=first_line.id if first_line else None,
            action="reject",
            reason=reason,
            hindsight_retained=bool(hs_id),
            actor_user_id=actor_user_id,
        )
    )
    session.flush()
    return match


def unmatch_reconciliation_match(
    session: Session,
    *,
    org_id: str,
    match_id: str,
    actor_user_id: str,
    reversal_date: date,
    period_id: str | None = None,
    reason: str = "Unmatched by authorized reviewer",
) -> ReconciliationMatch:
    match = session.exec(
        select(ReconciliationMatch)
        .where(ReconciliationMatch.org_id == org_id, ReconciliationMatch.id == match_id)
        .with_for_update()
    ).first()
    if match is None:
        raise AppError(404, "MATCH_NOT_FOUND", "Reconciliation match not found.")
    if match.status != "confirmed":
        raise AppError(409, "CANNOT_UNMATCH", "Only confirmed matches can be unmatched.")

    allocs = list(
        session.exec(
            select(ReconciliationAllocation).where(
                ReconciliationAllocation.org_id == org_id,
                ReconciliationAllocation.match_id == match.id,
                ReconciliationAllocation.status == "active",
            )
        ).all()
    )
    for a in allocs:
        ln = session.exec(
            select(BankStatementLine)
            .where(BankStatementLine.org_id == org_id, BankStatementLine.id == a.statement_line_id)
            .with_for_update()
        ).one()
        ln.matched_paise = max(0, ln.matched_paise - a.allocated_paise)
        ln.recon_status = "unmatched" if ln.matched_paise == 0 else "partially_matched"
        session.add(ln)
        a.status = "unmatched"
        session.add(a)

    # Reverse ONLY a journal created by this reconciliation adjustment
    if match.journal_id and match.match_category == "bank_adjustment":
        if not period_id:
            raise AppError(
                422, "PERIOD_REQUIRED", "period_id required to reverse adjustment journal."
            )
        _, rev = reverse_journal(
            session,
            org_id=org_id,
            journal_id=match.journal_id,
            actor_user_id=actor_user_id,
            reversal_date=reversal_date,
            period_id=period_id,
            description=reason,
        )
        match.reversal_journal_id = rev.id

    match.status = "unmatched"
    match.unmatched_by_user_id = actor_user_id
    match.unmatched_at = _utc_now()
    session.add(match)
    session.add(
        ReconciliationDecision(
            id=f"RDEC-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            match_id=match.id,
            statement_line_id=allocs[0].statement_line_id if allocs else None,
            action="unmatch",
            reason=reason,
            hindsight_retained=False,
            actor_user_id=actor_user_id,
        )
    )
    _audit(
        session,
        org_id,
        actor_user_id,
        "reconciliation_unmatched",
        "reconciliation_match",
        match.id,
        {"reason": reason, "reversal_journal_id": match.reversal_journal_id},
    )
    session.flush()
    return match


def get_reconciliation_summary(session: Session, *, org_id: str) -> dict[str, Any]:
    stmts = list(
        session.exec(select(BankStatement).where(BankStatement.org_id == org_id)).all()
    )
    lines = list(
        session.exec(select(BankStatementLine).where(BankStatementLine.org_id == org_id)).all()
    )
    accts = list(
        session.exec(select(BankAccount).where(BankAccount.org_id == org_id)).all()
    )
    confirmed_lines = [ln for ln in lines if ln.recon_status == "confirmed"]
    unmatched_lines = [
        ln
        for ln in lines
        if ln.recon_status in {"unmatched", "suggested_match", "partially_matched"}
    ]
    return {
        "bank_accounts_count": len(accts),
        "statements_count": len(stmts),
        "quarantined_statements_count": sum(1 for s in stmts if s.status == "quarantined"),
        "total_lines": len(lines),
        "confirmed_lines": len(confirmed_lines),
        "unmatched_lines_count": len(unmatched_lines),
        "unmatched_amount_paise": sum(
            (_line_amount(ln) - ln.matched_paise) for ln in unmatched_lines
        ),
        "confirmed_amount_paise": sum(ln.matched_paise for ln in confirmed_lines),
    }
