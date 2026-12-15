from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlmodel import Session, select

from app.core.errors import AppError
from app.models.entities import (
    Account,
    AuditEvent,
    Document,
    Invoice,
    Payable,
    PaymentAllocation,
    PaymentBatch,
    PaymentExport,
    PaymentItem,
    PaymentReservation,
    SettlementEvidence,
    Vendor,
)
from app.services.accounting import post_source_event, reverse_journal


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _audit(
    session: Session,
    *,
    org_id: str,
    actor: str,
    event_type: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditEvent(
            id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
            org_id=org_id,
            actor=actor,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            payload_json=payload or {},
        )
    )


def _compute_batch_freeze_hash(session: Session, org_id: str, items: list[PaymentItem]) -> str:
    parts: list[str] = []
    for it in sorted(items, key=lambda x: x.id):
        v = session.exec(
            select(Vendor).where(Vendor.org_id == org_id, Vendor.id == it.vendor_id)
        ).one()
        parts.append(f"{it.payable_id}:{it.allocated_paise}:{v.bank_account_masked}:{v.bank_ifsc}")
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def create_payment_batch(
    session: Session,
    *,
    org_id: str,
    maker_user_id: str,
    currency: str,
    items: list[dict[str, Any]],
) -> tuple[PaymentBatch, list[PaymentItem]]:
    if not items:
        raise AppError(422, "EMPTY_PAYMENT_BATCH", "Payment batch requires at least one item.")

    batch_id = f"PBAT-{uuid.uuid4().hex[:10].upper()}"
    batch_num = f"PAYB-{uuid.uuid4().hex[:6].upper()}"
    total_paise = 0

    batch = PaymentBatch(
        id=batch_id,
        org_id=org_id,
        batch_number=batch_num,
        currency=currency.strip().upper() or "INR",
        total_amount_paise=0,
        status="draft",
        maker_user_id=maker_user_id,
    )
    session.add(batch)
    session.flush()

    created_items: list[PaymentItem] = []
    for raw in items:
        payable_id = str(raw["payable_id"])
        amt = int(raw["amount_paise"])
        idem_key = str(
            raw.get("idempotency_key") or f"alloc-{batch_id}-{payable_id}-{uuid.uuid4().hex[:6]}"
        )
        if amt <= 0:
            raise AppError(
                422, "INVALID_PAYMENT_AMOUNT", "Allocated payment amount must be positive."
            )

        dup_alloc = session.exec(
            select(PaymentAllocation).where(
                PaymentAllocation.org_id == org_id,
                PaymentAllocation.idempotency_key == idem_key,
            )
        ).first()
        if dup_alloc is not None:
            raise AppError(409, "DUPLICATE_ALLOCATION", f"Duplicate allocation key: {idem_key}")

        payable = session.exec(
            select(Payable)
            .where(Payable.org_id == org_id, Payable.id == payable_id)
            .with_for_update()
        ).first()
        if payable is None:
            raise AppError(404, "PAYABLE_NOT_FOUND", f"Payable {payable_id} not found.")
        if payable.status in {"disputed", "settled", "reversed"}:
            raise AppError(409, "PAYABLE_NOT_PAYABLE", f"Payable {payable.id} is {payable.status}.")

        inv = session.exec(
            select(Invoice).where(Invoice.org_id == org_id, Invoice.id == payable.invoice_id)
        ).one()
        if inv.approval_status != "approved":
            raise AppError(409, "INVOICE_NOT_APPROVED", "Cannot pay an unapproved invoice.")

        available = payable.outstanding_paise - payable.reserved_paise
        if amt > available:
            raise AppError(
                409,
                "OVERPAYMENT_PREVENTED",
                f"Requested {amt} paise exceeds available unreserved balance {available} paise.",
            )

        vendor = session.exec(
            select(Vendor).where(Vendor.org_id == org_id, Vendor.id == payable.vendor_id)
        ).one()
        if not vendor.active:
            raise AppError(409, "VENDOR_INACTIVE", "Cannot schedule payment for inactive vendor.")

        pitem = PaymentItem(
            id=f"PITM-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            batch_id=batch.id,
            payable_id=payable.id,
            vendor_id=vendor.id,
            authorized_bank_masked=vendor.bank_account_masked,
            authorized_bank_ifsc=vendor.bank_ifsc,
            allocated_paise=amt,
            payment_reference=f"PREF-{uuid.uuid4().hex[:10].upper()}",
            status="pending",
        )
        session.add(pitem)
        session.flush()

        session.add(
            PaymentAllocation(
                id=f"PALC-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                payable_id=payable.id,
                payment_item_id=pitem.id,
                amount_paise=amt,
                status="allocated",
                idempotency_key=idem_key,
            )
        )
        session.add(
            PaymentReservation(
                id=f"PRES-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                payable_id=payable.id,
                payment_item_id=pitem.id,
                amount_paise=amt,
                status="active",
            )
        )
        payable.reserved_paise += amt
        payable.updated_at = _utc_now()
        session.add(payable)

        inv.payment_status = "reserved"
        session.add(inv)

        total_paise += amt
        created_items.append(pitem)

    batch.total_amount_paise = total_paise
    batch.frozen_hash = _compute_batch_freeze_hash(session, org_id, created_items)
    session.add(batch)

    _audit(
        session,
        org_id=org_id,
        actor=maker_user_id,
        event_type="payment_batch.created",
        entity_type="payment_batch",
        entity_id=batch.id,
        payload={"batch_number": batch.batch_number, "total_paise": total_paise},
    )
    return batch, created_items


def submit_payment_batch(
    session: Session,
    *,
    org_id: str,
    batch_id: str,
    actor_user_id: str,
) -> PaymentBatch:
    batch = session.exec(
        select(PaymentBatch)
        .where(PaymentBatch.org_id == org_id, PaymentBatch.id == batch_id)
        .with_for_update()
    ).first()
    if batch is None:
        raise AppError(404, "BATCH_NOT_FOUND", "Payment batch not found.")
    if batch.status != "draft":
        raise AppError(409, "INVALID_BATCH_STATE", f"Batch is {batch.status}, expected draft.")
    batch.status = "pending_authorization"
    session.add(batch)
    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="payment_batch.submitted",
        entity_type="payment_batch",
        entity_id=batch.id,
    )
    return batch


def authorize_payment_batch(
    session: Session,
    *,
    org_id: str,
    batch_id: str,
    checker_user_id: str,
) -> PaymentBatch:
    batch = session.exec(
        select(PaymentBatch)
        .where(PaymentBatch.org_id == org_id, PaymentBatch.id == batch_id)
        .with_for_update()
    ).first()
    if batch is None:
        raise AppError(404, "BATCH_NOT_FOUND", "Payment batch not found.")
    if batch.status == "authorized":
        raise AppError(409, "BATCH_ALREADY_AUTHORIZED", "Payment batch is already authorized.")
    if batch.status != "pending_authorization":
        raise AppError(
            409,
            "INVALID_BATCH_STATE",
            f"Batch must be pending_authorization before authorization (current={batch.status}).",
        )
    if checker_user_id == batch.maker_user_id:
        raise AppError(
            403,
            "MAKER_CHECKER_VIOLATION",
            "Maker-checker policy prohibits authorizing a payment batch you created.",
        )

    items = list(
        session.exec(
            select(PaymentItem).where(
                PaymentItem.org_id == org_id, PaymentItem.batch_id == batch.id
            )
        ).all()
    )
    current_hash = _compute_batch_freeze_hash(session, org_id, items)
    if batch.frozen_hash and current_hash != batch.frozen_hash:
        batch.status = "draft"
        session.add(batch)
        raise AppError(
            409,
            "PAYMENT_DETAILS_CHANGED",
            "Vendor bank details or payment items changed after creation; "
            "batch returned to draft for reapproval.",
        )

    batch.status = "authorized"
    batch.checker_user_id = checker_user_id
    batch.authorized_at = _utc_now()
    session.add(batch)
    _audit(
        session,
        org_id=org_id,
        actor=checker_user_id,
        event_type="payment_batch.authorized",
        entity_type="payment_batch",
        entity_id=batch.id,
    )
    return batch


def export_payment_batch_csv(
    session: Session,
    *,
    org_id: str,
    batch_id: str,
    actor_user_id: str,
) -> tuple[PaymentExport, bool]:
    batch = session.exec(
        select(PaymentBatch)
        .where(PaymentBatch.org_id == org_id, PaymentBatch.id == batch_id)
        .with_for_update()
    ).first()
    if batch is None:
        raise AppError(404, "BATCH_NOT_FOUND", "Payment batch not found.")
    if batch.status not in {"authorized", "exported"}:
        raise AppError(
            409,
            "BATCH_NOT_AUTHORIZED",
            f"Batch must be authorized before export (current={batch.status}).",
        )

    items = list(
        session.exec(
            select(PaymentItem).where(
                PaymentItem.org_id == org_id, PaymentItem.batch_id == batch.id
            )
        ).all()
    )
    prior_exports = session.exec(
        select(PaymentExport).where(
            PaymentExport.org_id == org_id, PaymentExport.batch_id == batch.id
        )
    ).all()
    next_ver = len(prior_exports) + 1
    repeat_warning = next_ver > 1

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "payment_reference",
            "vendor_name",
            "bank_account_masked",
            "ifsc",
            "currency",
            "amount_inr",
            "notice",
        ]
    )
    for it in items:
        v = session.exec(
            select(Vendor).where(Vendor.org_id == org_id, Vendor.id == it.vendor_id)
        ).one()
        w.writerow(
            [
                it.payment_reference,
                v.name,
                it.authorized_bank_masked,
                it.authorized_bank_ifsc,
                batch.currency,
                f"{it.allocated_paise / 100:.2f}",
                "GENERIC_CSV_DEMO_ONLY_NOT_LIVE_BANK_TRANSMISSION",
            ]
        )
        it.status = "exported"
        session.add(it)
        inv = session.exec(
            select(Invoice)
            .join(Payable, (Payable.invoice_id == Invoice.id) & (Payable.org_id == Invoice.org_id))
            .where(Payable.org_id == org_id, Payable.id == it.payable_id)
        ).one()
        inv.settlement_status = "settlement_pending"
        session.add(inv)

    csv_content = buf.getvalue()
    checksum = hashlib.sha256(csv_content.encode("utf-8")).hexdigest()
    exp = PaymentExport(
        id=f"PEXP-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        batch_id=batch.id,
        export_version=next_ver,
        format_code="generic_csv_demo",
        sha256_checksum=checksum,
        file_content_csv=csv_content,
        exported_by_user_id=actor_user_id,
    )
    session.add(exp)

    batch.status = "exported"
    batch.exported_at = _utc_now()
    session.add(batch)
    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="payment_batch.exported",
        entity_type="payment_export",
        entity_id=exp.id,
        payload={"batch_id": batch.id, "version": next_ver, "checksum": checksum},
    )
    return exp, repeat_warning


_UTR_PATTERN = re.compile(r"^[A-Za-z0-9\-/]{6,40}$")


def record_settlement_evidence(
    session: Session,
    *,
    org_id: str,
    batch_id: str,
    payment_item_id: str,
    verifier_user_id: str,
    settlement_date: date,
    utr_reference: str,
    confirmed_amount_paise: int,
    period_id: str,
    status: str = "verified",
    evidence_note: str = "",
    evidence_document_id: str | None = None,
    evidence_type: str = "utr_advice",
) -> SettlementEvidence:
    if status not in {"verified", "failed"}:
        raise AppError(422, "INVALID_SETTLEMENT_STATUS", "Status must be verified or failed.")
    if evidence_type not in {"bank_confirmation", "statement_line", "utr_advice"}:
        raise AppError(422, "INVALID_EVIDENCE_TYPE", "Invalid settlement evidence type.")

    clean_utr = utr_reference.strip()
    if status == "verified":
        if not _UTR_PATTERN.match(clean_utr):
            raise AppError(
                422,
                "INVALID_UTR_REFERENCE",
                "Verified settlement requires a valid 6-40 character alphanumeric UTR reference.",
            )
        if evidence_type == "bank_confirmation" and not evidence_document_id:
            raise AppError(
                422,
                "EVIDENCE_DOCUMENT_REQUIRED",
                "Bank confirmation evidence type requires an uploaded evidence_document_id.",
            )
        if evidence_document_id:
            doc = session.exec(
                select(Document).where(
                    Document.org_id == org_id, Document.id == evidence_document_id
                )
            ).first()
            if doc is None:
                raise AppError(404, "EVIDENCE_DOCUMENT_NOT_FOUND", "Evidence document not found.")
        dup_utr = session.exec(
            select(SettlementEvidence).where(
                SettlementEvidence.org_id == org_id,
                SettlementEvidence.utr_reference == clean_utr,
                SettlementEvidence.status == "verified",
            )
        ).first()
        if dup_utr is not None:
            raise AppError(
                409,
                "DUPLICATE_UTR_REFERENCE",
                f"UTR reference {clean_utr} is already used by settlement {dup_utr.id}.",
            )

    idem_key = f"settle-{payment_item_id}"
    existing = session.exec(
        select(SettlementEvidence).where(
            SettlementEvidence.org_id == org_id,
            SettlementEvidence.idempotency_key == idem_key,
        )
    ).first()
    if existing is not None:
        raise AppError(
            409,
            "DUPLICATE_SETTLEMENT_CONFIRMATION",
            f"Settlement for item {payment_item_id} already recorded.",
        )

    batch = session.exec(
        select(PaymentBatch)
        .where(PaymentBatch.org_id == org_id, PaymentBatch.id == batch_id)
        .with_for_update()
    ).first()
    if batch is None:
        raise AppError(404, "BATCH_NOT_FOUND", "Payment batch not found.")
    if batch.status not in {"exported", "settlement_pending", "partially_settled"}:
        raise AppError(
            409,
            "BATCH_NOT_EXPORTED",
            f"Batch must be exported before recording settlement (current={batch.status}).",
        )

    item = session.exec(
        select(PaymentItem)
        .where(
            PaymentItem.org_id == org_id,
            PaymentItem.batch_id == batch.id,
            PaymentItem.id == payment_item_id,
        )
        .with_for_update()
    ).first()
    if item is None:
        raise AppError(404, "PAYMENT_ITEM_NOT_FOUND", "Payment item not found.")

    payable = session.exec(
        select(Payable)
        .where(Payable.org_id == org_id, Payable.id == item.payable_id)
        .with_for_update()
    ).one()
    inv = session.exec(
        select(Invoice).where(Invoice.org_id == org_id, Invoice.id == payable.invoice_id)
    ).one()
    res = session.exec(
        select(PaymentReservation).where(
            PaymentReservation.org_id == org_id,
            PaymentReservation.payment_item_id == item.id,
            PaymentReservation.status == "active",
        )
    ).first()
    alloc = session.exec(
        select(PaymentAllocation).where(
            PaymentAllocation.org_id == org_id,
            PaymentAllocation.payment_item_id == item.id,
        )
    ).first()

    journal_id: str | None = None
    if status == "verified":
        if confirmed_amount_paise <= 0 or confirmed_amount_paise > item.allocated_paise:
            raise AppError(
                422,
                "INVALID_CONFIRMED_AMOUNT",
                "Confirmed amount must be positive and cannot exceed allocated item amount.",
            )
        accts = {
            a.code: a for a in session.exec(select(Account).where(Account.org_id == org_id)).all()
        }
        ap_acct = accts.get("2100")
        bank_acct = accts.get("1100")
        if not ap_acct or not bank_acct:
            raise AppError(422, "MISSING_COA_ACCOUNTS", "Accounts 1100 and 2100 required.")

        journal, _, _ = post_source_event(
            session,
            org_id=org_id,
            actor_user_id=verifier_user_id,
            source_type="payment_settlement",
            source_id=item.id,
            idempotency_key=f"settle-jrn-{item.id}",
            transaction_date=settlement_date,
            period_id=period_id,
            description=f"Verified Settlement {item.payment_reference} (UTR {utr_reference})",
            lines=[
                {
                    "account_id": ap_acct.id,
                    "debit_paise": confirmed_amount_paise,
                    "credit_paise": 0,
                    "description": f"Clear AP {item.payment_reference}",
                    "vendor_id": payable.vendor_id,
                },
                {
                    "account_id": bank_acct.id,
                    "debit_paise": 0,
                    "credit_paise": confirmed_amount_paise,
                    "description": f"Bank disbursement {utr_reference}",
                    "vendor_id": payable.vendor_id,
                },
            ],
            currency=batch.currency,
        )
        journal_id = journal.id
        payable.reserved_paise = max(0, payable.reserved_paise - item.allocated_paise)
        payable.settled_paise += confirmed_amount_paise
        payable.outstanding_paise = max(0, payable.outstanding_paise - confirmed_amount_paise)
        payable.status = "settled" if payable.outstanding_paise == 0 else "partially_paid"
        item.status = "settled"
        if res:
            res.status = "settled"
            session.add(res)
        if alloc:
            alloc.status = "settled"
            session.add(alloc)
        inv.payment_status = "paid" if payable.outstanding_paise == 0 else "partially_paid"
        inv.settlement_status = "settled" if payable.outstanding_paise == 0 else "partially_settled"
    else:
        # Failed payment releases reservation cleanly
        payable.reserved_paise = max(0, payable.reserved_paise - item.allocated_paise)
        item.status = "failed"
        item.failure_reason = evidence_note or "Bank settlement failed"
        if res:
            res.status = "released"
            res.released_at = _utc_now()
            session.add(res)
        if alloc:
            alloc.status = "reversed"
            session.add(alloc)
        inv.payment_status = "partially_paid" if payable.settled_paise > 0 else "unpaid"
        inv.settlement_status = "failed"

    payable.updated_at = _utc_now()
    session.add(payable)
    session.add(item)
    session.add(inv)

    ev = SettlementEvidence(
        id=f"SETV-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        batch_id=batch.id,
        payment_item_id=item.id,
        settlement_date=settlement_date,
        utr_reference=utr_reference.strip(),
        confirmed_amount_paise=confirmed_amount_paise if status == "verified" else 0,
        evidence_note=evidence_note.strip(),
        status=status,
        journal_id=journal_id,
        verified_by_user_id=verifier_user_id,
        idempotency_key=idem_key,
    )
    session.add(ev)
    session.flush()

    all_items = list(
        session.exec(
            select(PaymentItem).where(
                PaymentItem.org_id == org_id, PaymentItem.batch_id == batch.id
            )
        ).all()
    )
    statuses = {it.status for it in all_items}
    if statuses == {"settled"}:
        batch.status = "settled"
    elif statuses == {"failed"}:
        batch.status = "failed"
    elif "settled" in statuses:
        batch.status = "partially_settled"
    else:
        batch.status = "settlement_pending"
    session.add(batch)

    _audit(
        session,
        org_id=org_id,
        actor=verifier_user_id,
        event_type=f"settlement.{status}",
        entity_type="settlement_evidence",
        entity_id=ev.id,
        payload={"batch_id": batch.id, "utr": utr_reference, "journal_id": journal_id},
    )
    return ev


def cancel_payment_batch(
    session: Session,
    *,
    org_id: str,
    batch_id: str,
    actor_user_id: str,
) -> PaymentBatch:
    batch = session.exec(
        select(PaymentBatch)
        .where(PaymentBatch.org_id == org_id, PaymentBatch.id == batch_id)
        .with_for_update()
    ).first()
    if batch is None:
        raise AppError(404, "BATCH_NOT_FOUND", "Payment batch not found.")
    if batch.status in {"settled", "partially_settled"}:
        raise AppError(409, "CANNOT_CANCEL_SETTLED_BATCH", "Settled batches cannot be cancelled.")

    items = list(
        session.exec(
            select(PaymentItem).where(
                PaymentItem.org_id == org_id, PaymentItem.batch_id == batch.id
            )
        ).all()
    )
    for it in items:
        res = session.exec(
            select(PaymentReservation).where(
                PaymentReservation.org_id == org_id,
                PaymentReservation.payment_item_id == it.id,
                PaymentReservation.status == "active",
            )
        ).first()
        if res:
            res.status = "released"
            res.released_at = _utc_now()
            session.add(res)
            payable = session.exec(
                select(Payable)
                .where(Payable.org_id == org_id, Payable.id == it.payable_id)
                .with_for_update()
            ).one()
            payable.reserved_paise = max(0, payable.reserved_paise - res.amount_paise)
            session.add(payable)
            inv = session.exec(
                select(Invoice).where(Invoice.org_id == org_id, Invoice.id == payable.invoice_id)
            ).one()
            inv.payment_status = "partially_paid" if payable.settled_paise > 0 else "unpaid"
            session.add(inv)
        it.status = "cancelled"
        session.add(it)

    batch.status = "cancelled"
    session.add(batch)
    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="payment_batch.cancelled",
        entity_type="payment_batch",
        entity_id=batch.id,
    )
    return batch


def reverse_settled_payment(
    session: Session,
    *,
    org_id: str,
    evidence_id: str,
    actor_user_id: str,
    reversal_date: date,
    period_id: str,
    reason: str = "Payment returned / reversed",
) -> SettlementEvidence:
    ev = session.exec(
        select(SettlementEvidence)
        .where(SettlementEvidence.org_id == org_id, SettlementEvidence.id == evidence_id)
        .with_for_update()
    ).first()
    if ev is None:
        raise AppError(404, "SETTLEMENT_NOT_FOUND", "Settlement evidence not found.")
    if ev.status != "verified" or not ev.journal_id:
        raise AppError(
            409, "SETTLEMENT_NOT_REVERSIBLE", "Only verified settlements can be reversed."
        )

    reverse_journal(
        session,
        org_id=org_id,
        journal_id=ev.journal_id,
        actor_user_id=actor_user_id,
        reversal_date=reversal_date,
        period_id=period_id,
        description=reason,
    )
    item = session.exec(
        select(PaymentItem).where(
            PaymentItem.org_id == org_id, PaymentItem.id == ev.payment_item_id
        )
    ).one()
    payable = session.exec(
        select(Payable)
        .where(Payable.org_id == org_id, Payable.id == item.payable_id)
        .with_for_update()
    ).one()
    payable.settled_paise = max(0, payable.settled_paise - ev.confirmed_amount_paise)
    payable.outstanding_paise += ev.confirmed_amount_paise
    payable.status = "partially_paid" if payable.settled_paise > 0 else "open"
    payable.updated_at = _utc_now()
    session.add(payable)

    ev.status = "reversed"
    session.add(ev)
    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="settlement.reversed",
        entity_type="settlement_evidence",
        entity_id=ev.id,
        payload={"amount_paise": ev.confirmed_amount_paise},
    )
    return ev
