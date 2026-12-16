from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlmodel import Session, select

from app.core.demo import require_synthetic_demo_org
from app.core.errors import AppError
from app.models.entities import (
    Account,
    ARCreditNote,
    ARInvoice,
    ARInvoiceLine,
    AuditEvent,
    Customer,
    CustomerCredit,
    CustomerReceipt,
    HSNClassification,
    Journal,
    JournalLine,
    OrgTaxRegistration,
    Payable,
    ReceiptAllocation,
    Receivable,
    RegulatorySource,
    SACClassification,
    TaxRate,
    TaxRuleVersion,
)
from app.services.accounting import post_source_event, reverse_journal
from app.services.tax import VALID_STATE_CODES, validate_gstin

_HALF_UP = ROUND_HALF_UP


def _utc_now() -> datetime:
    return datetime.now(UTC)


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


def _coa_by_code(session: Session, org_id: str) -> dict[str, Account]:
    accts = list(session.exec(select(Account).where(Account.org_id == org_id)).all())
    return {a.code: a for a in accts}


def _recompute_receivable_status(r: Receivable) -> None:
    r.outstanding_paise = max(
        0,
        r.posted_paise
        + r.debit_adj_paise
        - r.credit_adj_paise
        - r.allocated_receipt_paise
        - r.writeoff_paise,
    )
    if r.status == "reversed":
        return
    if r.outstanding_paise == 0:
        is_wo = r.writeoff_paise > 0 and r.allocated_receipt_paise == 0
        r.status = "written_off" if is_wo else "paid"
    elif r.allocated_receipt_paise > 0:
        r.status = "partially_paid"
    elif r.disputed_paise > 0:
        r.status = "disputed"
    else:
        r.status = "open"
    r.updated_at = _utc_now()


def create_ar_invoice(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    customer_id: str,
    invoice_number: str,
    invoice_date: date,
    due_date: date,
    items: list[dict[str, Any]],
    currency: str = "INR",
    hsn_sac_code: str = "998314",
    place_of_supply_state: str = "27",
    note_type: str = "invoice",
    parent_ar_invoice_id: str | None = None,
    override_credit_limit: bool = False,
) -> ARInvoice:
    cust = session.exec(
        select(Customer).where(Customer.org_id == org_id, Customer.id == customer_id)
    ).first()
    if cust is None:
        raise AppError(404, "CUSTOMER_NOT_FOUND", "Customer not found.")
    if cust.status != "active":
        raise AppError(409, "CUSTOMER_ARCHIVED", "Cannot invoice an archived customer.")
    if not items:
        raise AppError(422, "EMPTY_INVOICE_LINES", "At least one invoice line is required.")

    num = invoice_number.strip().upper()
    if session.exec(
        select(ARInvoice).where(ARInvoice.org_id == org_id, ARInvoice.invoice_number == num)
    ).first():
        raise AppError(409, "DUPLICATE_AR_INVOICE", f"AR invoice {num} already exists.")

    subtotal = 0
    discount_total = 0
    tax_total = 0
    line_objs: list[ARInvoiceLine] = []
    inv_id = f"ARINV-{uuid.uuid4().hex[:10].upper()}"
    for idx, raw in enumerate(items, start=1):
        if "quantity" in raw:
            raise AppError(422, "INVALID_QUANTITY_FIELD", "Use qty, not quantity, on AR lines.")
        qty = Decimal(str(raw.get("qty", "1")))
        unit_p = int(raw["unit_price_paise"])
        disc_p = int(raw.get("discount_paise", 0))
        tax_bps = int(raw.get("tax_bps", 0))
        if qty <= 0 or unit_p < 0 or disc_p < 0:
            raise AppError(422, "INVALID_LINE_VALUES", f"Line {idx} has invalid qty/price.")
        gross = int((qty * Decimal(unit_p)).quantize(Decimal("1"), rounding=_HALF_UP))
        net = max(0, gross - disc_p)
        line_tax = int(
            (Decimal(net) * Decimal(tax_bps) / Decimal(10000)).quantize(
                Decimal("1"), rounding=_HALF_UP
            )
        )
        subtotal += gross
        discount_total += disc_p
        tax_total += line_tax
        line_objs.append(
            ARInvoiceLine(
                id=f"ARLN-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                ar_invoice_id=inv_id,
                line_ref=str(raw.get("line_ref") or idx * 10),
                description=str(raw["description"]).strip(),
                hsn_sac_code=str(raw.get("hsn_sac_code") or hsn_sac_code),
                qty=qty,
                unit_price_paise=unit_p,
                discount_paise=disc_p,
                tax_bps=tax_bps,
                tax_paise=line_tax,
                line_total_paise=net + line_tax,
            )
        )

    total = max(0, subtotal - discount_total) + tax_total
    if cust.credit_limit_paise > 0 and not override_credit_limit:
        open_bal = sum(
            r.outstanding_paise
            for r in session.exec(
                select(Receivable).where(
                    Receivable.org_id == org_id, Receivable.customer_id == customer_id
                )
            ).all()
        )
        if open_bal + total > cust.credit_limit_paise:
            raise AppError(
                409,
                "CREDIT_LIMIT_EXCEEDED",
                f"Customer credit limit {cust.credit_limit_paise} exceeded "
                f"(open {open_bal} + invoice {total}).",
            )

    inv = ARInvoice(
        id=inv_id,
        org_id=org_id,
        customer_id=customer_id,
        invoice_number=num,
        note_type=note_type,
        parent_ar_invoice_id=parent_ar_invoice_id,
        invoice_date=invoice_date,
        due_date=due_date,
        currency=currency.strip().upper() or cust.currency,
        subtotal_paise=subtotal,
        discount_paise=discount_total,
        tax_paise=tax_total,
        total_paise=total,
        hsn_sac_code=hsn_sac_code,
        place_of_supply_state=place_of_supply_state,
        tax_status="uncalculated",
        approval_status="draft",
        revenue_status="unrecognized",
        created_by_user_id=actor_user_id,
    )
    session.add(inv)
    for ln in line_objs:
        session.add(ln)
    _audit(
        session,
        org_id,
        actor_user_id,
        "ar_invoice_created",
        "ar_invoice",
        inv.id,
        {"invoice_number": num, "total_paise": total},
    )
    session.flush()
    return inv


def compute_ar_invoice_tax(
    session: Session,
    *,
    org_id: str,
    ar_invoice_id: str,
    actor_user_id: str,
    allow_synthetic_demo: bool = False,
) -> dict[str, Any]:
    if allow_synthetic_demo:
        require_synthetic_demo_org(org_id)
    inv = session.exec(
        select(ARInvoice).where(ARInvoice.org_id == org_id, ARInvoice.id == ar_invoice_id)
    ).first()
    if inv is None:
        raise AppError(404, "AR_INVOICE_NOT_FOUND", "AR invoice not found.")
    cust = session.exec(
        select(Customer).where(Customer.org_id == org_id, Customer.id == inv.customer_id)
    ).one()
    org_reg = session.exec(
        select(OrgTaxRegistration).where(
            OrgTaxRegistration.org_id == org_id, OrgTaxRegistration.is_primary.is_(True)
        )
    ).first()

    supplier_state = org_reg.state_code if org_reg else ""
    pos = inv.place_of_supply_state or (
        cust.gstin[:2] if cust.gstin and validate_gstin(cust.gstin) else ""
    )
    if not supplier_state or pos not in VALID_STATE_CODES:
        inv.tax_status = "unsupported"
        inv.tax_statutory_ref = "UNSUPPORTED_REVIEW_REQUIRED"
        session.add(inv)
        session.flush()
        return {
            "status": "unsupported",
            "reason": "Missing org GST registration or place of supply.",
        }

    # Look up HSN/SAC effective rate
    hsn = session.exec(
        select(HSNClassification).where(
            HSNClassification.org_id == org_id, HSNClassification.code == inv.hsn_sac_code
        )
    ).first()
    sac = (
        None
        if hsn
        else session.exec(
            select(SACClassification).where(
                SACClassification.org_id == org_id, SACClassification.code == inv.hsn_sac_code
            )
        ).first()
    )
    if hsn is None and sac is None:
        inv.tax_status = "unsupported"
        inv.tax_statutory_ref = "UNSUPPORTED_HSN_SAC"
        session.add(inv)
        session.flush()
        return {"status": "unsupported", "reason": f"HSN/SAC {inv.hsn_sac_code} not configured."}

    rate_bps = hsn.gst_rate_bps if hsn else sac.gst_rate_bps  # type: ignore[union-attr]
    # Check if active GST rule is pending_ca_review
    gst_rule = session.exec(
        select(TaxRuleVersion).where(
            TaxRuleVersion.org_id == org_id,
            TaxRuleVersion.status == "active",
            TaxRuleVersion.effective_from <= inv.invoice_date,
        )
    ).first()
    if gst_rule and gst_rule.regulatory_source_id:
        src = session.exec(
            select(RegulatorySource).where(
                RegulatorySource.org_id == org_id,
                RegulatorySource.id == gst_rule.regulatory_source_id,
            )
        ).first()
        if (
            src
            and src.professional_review_status == "pending_ca_review"
            and not allow_synthetic_demo
        ):
            inv.tax_status = "pending_ca_review"
            session.add(inv)
            session.flush()
            return {"status": "pending_ca_review", "reason": "CA validation required for GST rule."}

    # Also check TaxRate if present
    if gst_rule:
        tr = session.exec(
            select(TaxRate).where(
                TaxRate.org_id == org_id, TaxRate.rule_version_id == gst_rule.id
            )
        ).first()
        if tr and tr.rate_bps > 0 and rate_bps == 0:
            rate_bps = tr.rate_bps

    taxable = max(0, inv.subtotal_paise - inv.discount_paise)
    total_tax = int(
        (Decimal(taxable) * Decimal(rate_bps) / Decimal(10000)).quantize(
            Decimal("1"), rounding=_HALF_UP
        )
    )
    supply_type = "intra_state" if supplier_state == pos else "inter_state"
    inv.tax_paise = total_tax
    inv.total_paise = taxable + total_tax
    inv.tax_regime_code = "gst_2017"
    inv.tax_statutory_ref = (
        f"CGST/SGST ({rate_bps} bps)"
        if supply_type == "intra_state"
        else f"IGST ({rate_bps} bps)"
    )
    inv.tax_status = "calculated"
    inv.updated_at = _utc_now()
    session.add(inv)
    _audit(
        session,
        org_id,
        actor_user_id,
        "ar_invoice_tax_computed",
        "ar_invoice",
        inv.id,
        {"supply_type": supply_type, "tax_paise": total_tax, "rate_bps": rate_bps},
    )
    session.flush()
    return {
        "status": "calculated",
        "supply_type": supply_type,
        "taxable_base_paise": taxable,
        "tax_paise": total_tax,
        "total_paise": inv.total_paise,
        "statutory_ref": inv.tax_statutory_ref,
    }


def approve_ar_invoice(
    session: Session,
    *,
    org_id: str,
    ar_invoice_id: str,
    approver_user_id: str,
) -> ARInvoice:
    inv = session.exec(
        select(ARInvoice)
        .where(ARInvoice.org_id == org_id, ARInvoice.id == ar_invoice_id)
        .with_for_update()
    ).first()
    if inv is None:
        raise AppError(404, "AR_INVOICE_NOT_FOUND", "AR invoice not found.")
    if inv.approval_status != "draft":
        raise AppError(409, "INVALID_APPROVAL_STATE", f"Invoice is already {inv.approval_status}.")
    inv.approval_status = "approved"
    inv.approved_by_user_id = approver_user_id
    inv.updated_at = _utc_now()
    session.add(inv)
    _audit(
        session,
        org_id,
        approver_user_id,
        "ar_invoice_approved",
        "ar_invoice",
        inv.id,
        {"invoice_number": inv.invoice_number},
    )
    session.flush()
    return inv


def recognize_ar_invoice_revenue(
    session: Session,
    *,
    org_id: str,
    ar_invoice_id: str,
    actor_user_id: str,
    period_id: str,
    transaction_date: date | None = None,
    allow_synthetic_demo: bool = False,
) -> dict[str, Any]:
    if allow_synthetic_demo:
        require_synthetic_demo_org(org_id)
    inv = session.exec(
        select(ARInvoice)
        .where(ARInvoice.org_id == org_id, ARInvoice.id == ar_invoice_id)
        .with_for_update()
    ).first()
    if inv is None:
        raise AppError(404, "AR_INVOICE_NOT_FOUND", "AR invoice not found.")
    if inv.approval_status != "approved":
        raise AppError(
            409,
            "AR_INVOICE_NOT_APPROVED",
            "AR invoice must be approved before revenue recognition & GL posting.",
        )
    if inv.tax_status in {"uncalculated", "unsupported"} or (
        inv.tax_status == "pending_ca_review" and not allow_synthetic_demo
    ):
        raise AppError(
            409,
            "TAX_REVIEW_REQUIRED",
            f"AR invoice tax status is '{inv.tax_status}'; specialist/CA review required.",
        )

    existing_rec = session.exec(
        select(Receivable).where(Receivable.org_id == org_id, Receivable.ar_invoice_id == inv.id)
    ).first()
    if existing_rec is not None:
        return {
            "ar_invoice_id": inv.id,
            "receivable_id": existing_rec.id,
            "journal_id": existing_rec.journal_id,
            "outstanding_paise": existing_rec.outstanding_paise,
            "idempotent": True,
        }

    accts = _coa_by_code(session, org_id)
    ar_acct = accts.get("1200")
    rev_acct = accts.get("4100")
    gst_out_acct = accts.get("2200")
    if not ar_acct or not rev_acct:
        raise AppError(422, "MISSING_COA_ACCOUNTS", "Accounts 1200 and 4100 are required.")

    net_rev = max(0, inv.subtotal_paise - inv.discount_paise)
    lines: list[dict[str, Any]] = [
        {
            "account_id": ar_acct.id,
            "debit_paise": inv.total_paise,
            "credit_paise": 0,
            "description": f"AR Control {inv.invoice_number}",
        },
        {
            "account_id": rev_acct.id,
            "debit_paise": 0,
            "credit_paise": net_rev,
            "description": f"Revenue {inv.invoice_number}",
        },
    ]
    if inv.tax_paise > 0:
        if not gst_out_acct:
            raise AppError(422, "MISSING_COA_ACCOUNTS", "Account 2200 (Output GST) required.")
        lines.append(
            {
                "account_id": gst_out_acct.id,
                "debit_paise": 0,
                "credit_paise": inv.tax_paise,
                "description": f"Output GST {inv.invoice_number}",
            }
        )

    journal, _, _ = post_source_event(
        session,
        org_id=org_id,
        actor_user_id=actor_user_id,
        source_type="ar_invoice_recognition",
        source_id=inv.id,
        idempotency_key=f"ar-rev-{inv.id}",
        transaction_date=transaction_date or inv.invoice_date,
        period_id=period_id,
        description=f"AR Revenue Recognition {inv.invoice_number}",
        lines=lines,
        currency=inv.currency,
    )

    rec = Receivable(
        id=f"RECV-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        customer_id=inv.customer_id,
        ar_invoice_id=inv.id,
        currency=inv.currency,
        original_paise=inv.total_paise,
        posted_paise=inv.total_paise,
        tax_paise=inv.tax_paise,
        outstanding_paise=inv.total_paise,
        due_date=inv.due_date,
        status="open",
        journal_id=journal.id,
    )
    session.add(rec)
    inv.revenue_status = "recognized"
    inv.journal_id = journal.id
    inv.recognized_by_user_id = actor_user_id
    inv.recognized_at = _utc_now()
    inv.updated_at = _utc_now()
    session.add(inv)
    _audit(
        session,
        org_id,
        actor_user_id,
        "ar_revenue_recognized",
        "ar_invoice",
        inv.id,
        {"receivable_id": rec.id, "journal_id": journal.id, "total_paise": inv.total_paise},
    )
    session.flush()
    return {
        "ar_invoice_id": inv.id,
        "receivable_id": rec.id,
        "journal_id": journal.id,
        "outstanding_paise": rec.outstanding_paise,
        "idempotent": False,
    }


def record_customer_receipt(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    customer_id: str,
    receipt_number: str,
    receipt_date: date,
    amount_paise: int,
    period_id: str,
    currency: str = "INR",
    payment_method: str = "bank_transfer",
    reference: str = "",
    utr_reference: str = "",
    bank_account_id: str | None = None,
    allocations: list[dict[str, Any]] | None = None,
    is_advance: bool = False,
    idempotency_key: str | None = None,
) -> CustomerReceipt:
    if amount_paise <= 0:
        raise AppError(422, "INVALID_RECEIPT_AMOUNT", "Receipt amount must be positive.")
    cust = session.exec(
        select(Customer).where(Customer.org_id == org_id, Customer.id == customer_id)
    ).first()
    if cust is None:
        raise AppError(404, "CUSTOMER_NOT_FOUND", "Customer not found.")

    idem = idempotency_key or f"rcpt-{receipt_number.strip().upper()}"
    existing = session.exec(
        select(CustomerReceipt).where(
            CustomerReceipt.org_id == org_id, CustomerReceipt.idempotency_key == idem
        )
    ).first()
    if existing is not None:
        return existing

    alloc_list = allocations or []
    alloc_sum = sum(int(a["allocated_paise"]) for a in alloc_list)
    if alloc_sum > amount_paise:
        raise AppError(
            422,
            "ALLOCATION_EXCEEDS_RECEIPT",
            f"Allocated total {alloc_sum} exceeds receipt amount {amount_paise}.",
        )

    accts = _coa_by_code(session, org_id)
    bank_acct = accts.get("1100")
    ar_acct = accts.get("1200")
    unapplied_acct = accts.get("2250")
    if not bank_acct or not ar_acct or not unapplied_acct:
        raise AppError(422, "MISSING_COA_ACCOUNTS", "Accounts 1100, 1200, and 2250 required.")

    rcpt_id = f"RCPT-{uuid.uuid4().hex[:10].upper()}"
    unallocated = amount_paise - alloc_sum

    j_lines: list[dict[str, Any]] = [
        {
            "account_id": bank_acct.id,
            "debit_paise": amount_paise,
            "credit_paise": 0,
            "description": f"Customer Receipt {receipt_number}",
        }
    ]
    if alloc_sum > 0:
        j_lines.append(
            {
                "account_id": ar_acct.id,
                "debit_paise": 0,
                "credit_paise": alloc_sum,
                "description": f"AR Settlement {receipt_number}",
            }
        )
    if unallocated > 0:
        j_lines.append(
            {
                "account_id": unapplied_acct.id,
                "debit_paise": 0,
                "credit_paise": unallocated,
                "description": f"Unapplied Cash / Advance {receipt_number}",
            }
        )

    journal, _, _ = post_source_event(
        session,
        org_id=org_id,
        actor_user_id=actor_user_id,
        source_type="customer_receipt",
        source_id=rcpt_id,
        idempotency_key=f"rcpt-jrn-{idem}",
        transaction_date=receipt_date,
        period_id=period_id,
        description=f"Customer Receipt {receipt_number} ({utr_reference or reference})",
        lines=j_lines,
        currency=currency,
    )

    rcpt = CustomerReceipt(
        id=rcpt_id,
        org_id=org_id,
        customer_id=customer_id,
        receipt_number=receipt_number.strip().upper(),
        receipt_date=receipt_date,
        currency=currency.strip().upper() or "INR",
        amount_paise=amount_paise,
        allocated_paise=alloc_sum,
        unallocated_paise=unallocated,
        payment_method=payment_method,
        reference=reference.strip(),
        utr_reference=utr_reference.strip(),
        bank_account_id=bank_account_id,
        is_advance=is_advance or (alloc_sum == 0),
        status="posted",
        journal_id=journal.id,
        idempotency_key=idem,
        created_by_user_id=actor_user_id,
    )
    session.add(rcpt)
    session.flush()

    for item in alloc_list:
        amt = int(item["allocated_paise"])
        if amt <= 0:
            raise AppError(422, "INVALID_ALLOCATION", "Allocation must be positive.")
        rec = session.exec(
            select(Receivable)
            .where(
                Receivable.org_id == org_id,
                Receivable.id == item["receivable_id"],
                Receivable.customer_id == customer_id,
            )
            .with_for_update()
        ).first()
        if rec is None:
            raise AppError(404, "RECEIVABLE_NOT_FOUND", "Receivable not found for customer.")
        if amt > rec.outstanding_paise:
            raise AppError(
                409,
                "OVER_ALLOCATION",
                f"Allocation {amt} exceeds receivable outstanding {rec.outstanding_paise}.",
            )
        rec.allocated_receipt_paise += amt
        _recompute_receivable_status(rec)
        session.add(rec)
        session.add(
            ReceiptAllocation(
                id=f"RAL-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                receipt_id=rcpt.id,
                receivable_id=rec.id,
                allocated_paise=amt,
                status="active",
                created_by_user_id=actor_user_id,
            )
        )

    if unallocated > 0:
        session.add(
            CustomerCredit(
                id=f"CCRD-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                customer_id=customer_id,
                source_type="advance" if is_advance else "overpayment",
                source_id=rcpt.id,
                currency=rcpt.currency,
                original_paise=unallocated,
                remaining_paise=unallocated,
                status="available",
            )
        )

    _audit(
        session,
        org_id,
        actor_user_id,
        "customer_receipt_posted",
        "customer_receipt",
        rcpt.id,
        {
            "amount_paise": amount_paise,
            "allocated_paise": alloc_sum,
            "unallocated_paise": unallocated,
            "journal_id": journal.id,
        },
    )
    session.flush()
    return rcpt


def allocate_receipt_to_receivables(
    session: Session,
    *,
    org_id: str,
    receipt_id: str,
    actor_user_id: str,
    allocations: list[dict[str, Any]],
    period_id: str,
    allocation_date: date | None = None,
) -> CustomerReceipt:
    rcpt = session.exec(
        select(CustomerReceipt)
        .where(CustomerReceipt.org_id == org_id, CustomerReceipt.id == receipt_id)
        .with_for_update()
    ).first()
    if rcpt is None:
        raise AppError(404, "RECEIPT_NOT_FOUND", "Customer receipt not found.")
    if rcpt.status == "reversed":
        raise AppError(409, "RECEIPT_REVERSED", "Cannot allocate a reversed receipt.")

    total_new = sum(int(a["allocated_paise"]) for a in allocations)
    if total_new <= 0:
        raise AppError(422, "INVALID_ALLOCATION", "Total allocation must be positive.")
    if total_new > rcpt.unallocated_paise:
        raise AppError(
            409,
            "INSUFFICIENT_UNALLOCATED_CASH",
            f"Requested {total_new} exceeds unallocated {rcpt.unallocated_paise}.",
        )

    accts = _coa_by_code(session, org_id)
    ar_acct = accts.get("1200")
    unapplied_acct = accts.get("2250")
    if not ar_acct or not unapplied_acct:
        raise AppError(422, "MISSING_COA_ACCOUNTS", "Accounts 1200 and 2250 required.")

    post_source_event(
        session,
        org_id=org_id,
        actor_user_id=actor_user_id,
        source_type="receipt_allocation",
        source_id=f"{rcpt.id}-{uuid.uuid4().hex[:6]}",
        idempotency_key=f"ralloc-{rcpt.id}-{rcpt.allocated_paise}-{total_new}",
        transaction_date=allocation_date or rcpt.receipt_date,
        period_id=period_id,
        description=f"Apply unapplied cash {rcpt.receipt_number}",
        lines=[
            {
                "account_id": unapplied_acct.id,
                "debit_paise": total_new,
                "credit_paise": 0,
                "description": f"Apply unapplied cash {rcpt.receipt_number}",
            },
            {
                "account_id": ar_acct.id,
                "debit_paise": 0,
                "credit_paise": total_new,
                "description": f"Clear AR {rcpt.receipt_number}",
            },
        ],
        currency=rcpt.currency,
    )

    for item in allocations:
        amt = int(item["allocated_paise"])
        rec = session.exec(
            select(Receivable)
            .where(
                Receivable.org_id == org_id,
                Receivable.id == item["receivable_id"],
                Receivable.customer_id == rcpt.customer_id,
            )
            .with_for_update()
        ).first()
        if rec is None:
            raise AppError(404, "RECEIVABLE_NOT_FOUND", "Receivable not found.")
        if amt > rec.outstanding_paise:
            raise AppError(409, "OVER_ALLOCATION", "Allocation exceeds receivable outstanding.")
        rec.allocated_receipt_paise += amt
        _recompute_receivable_status(rec)
        session.add(rec)
        session.add(
            ReceiptAllocation(
                id=f"RAL-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                receipt_id=rcpt.id,
                receivable_id=rec.id,
                allocated_paise=amt,
                status="active",
                created_by_user_id=actor_user_id,
            )
        )

    rcpt.allocated_paise += total_new
    rcpt.unallocated_paise -= total_new
    session.add(rcpt)

    cred = session.exec(
        select(CustomerCredit).where(
            CustomerCredit.org_id == org_id,
            CustomerCredit.source_id == rcpt.id,
            CustomerCredit.status == "available",
        )
    ).first()
    if cred is not None:
        cred.remaining_paise = rcpt.unallocated_paise
        if cred.remaining_paise == 0:
            cred.status = "exhausted"
        session.add(cred)

    session.flush()
    return rcpt


def create_ar_credit_note_or_writeoff(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    receivable_id: str,
    note_number: str,
    note_type: str,
    amount_paise: int,
    tax_paise: int,
    reason: str,
    period_id: str,
    txn_date: date,
) -> ARCreditNote:
    if note_type not in {"credit_note", "debit_note", "write_off"}:
        raise AppError(422, "INVALID_NOTE_TYPE", "Must be credit_note, debit_note, or write_off.")
    total = amount_paise + tax_paise
    if total <= 0:
        raise AppError(422, "INVALID_NOTE_AMOUNT", "Note total must be positive.")

    rec = session.exec(
        select(Receivable)
        .where(Receivable.org_id == org_id, Receivable.id == receivable_id)
        .with_for_update()
    ).first()
    if rec is None:
        raise AppError(404, "RECEIVABLE_NOT_FOUND", "Receivable not found.")
    if note_type in {"credit_note", "write_off"} and total > rec.outstanding_paise:
        raise AppError(
            409,
            "EXCEEDS_OUTSTANDING",
            f"Adjustment {total} exceeds outstanding {rec.outstanding_paise}.",
        )

    accts = _coa_by_code(session, org_id)
    ar_acct = accts.get("1200")
    rev_acct = accts.get("4100")
    gst_acct = accts.get("2200")
    wo_acct = accts.get("5410")
    if not ar_acct or not rev_acct or not wo_acct:
        raise AppError(422, "MISSING_COA_ACCOUNTS", "Accounts 1200, 4100, and 5410 required.")

    lines: list[dict[str, Any]] = []
    if note_type == "write_off":
        lines = [
            {
                "account_id": wo_acct.id,
                "debit_paise": total,
                "credit_paise": 0,
                "description": f"Write-off {note_number}: {reason}",
            },
            {
                "account_id": ar_acct.id,
                "debit_paise": 0,
                "credit_paise": total,
                "description": f"Clear AR {note_number}",
            },
        ]
        rec.writeoff_paise += total
    elif note_type == "credit_note":
        lines.append(
            {
                "account_id": rev_acct.id,
                "debit_paise": amount_paise,
                "credit_paise": 0,
                "description": f"Credit Note {note_number}",
            }
        )
        if tax_paise > 0 and gst_acct:
            lines.append(
                {
                    "account_id": gst_acct.id,
                    "debit_paise": tax_paise,
                    "credit_paise": 0,
                    "description": f"Output GST reversal {note_number}",
                }
            )
        lines.append(
            {
                "account_id": ar_acct.id,
                "debit_paise": 0,
                "credit_paise": total,
                "description": f"Reduce AR {note_number}",
            }
        )
        rec.credit_adj_paise += total
    else:
        lines.append(
            {
                "account_id": ar_acct.id,
                "debit_paise": total,
                "credit_paise": 0,
                "description": f"Debit Note {note_number}",
            }
        )
        lines.append(
            {
                "account_id": rev_acct.id,
                "debit_paise": 0,
                "credit_paise": amount_paise,
                "description": f"Debit Note Revenue {note_number}",
            }
        )
        if tax_paise > 0 and gst_acct:
            lines.append(
                {
                    "account_id": gst_acct.id,
                    "debit_paise": 0,
                    "credit_paise": tax_paise,
                    "description": f"Debit Note Output GST {note_number}",
                }
            )
        rec.debit_adj_paise += total

    cn_id = f"ARCN-{uuid.uuid4().hex[:10].upper()}"
    journal, _, _ = post_source_event(
        session,
        org_id=org_id,
        actor_user_id=actor_user_id,
        source_type=f"ar_{note_type}",
        source_id=cn_id,
        idempotency_key=f"arcn-{note_number.strip().upper()}",
        transaction_date=txn_date,
        period_id=period_id,
        description=f"AR {note_type} {note_number}",
        lines=lines,
        currency=rec.currency,
    )

    _recompute_receivable_status(rec)
    session.add(rec)
    cn = ARCreditNote(
        id=cn_id,
        org_id=org_id,
        customer_id=rec.customer_id,
        ar_invoice_id=rec.ar_invoice_id,
        receivable_id=rec.id,
        note_number=note_number.strip().upper(),
        note_type=note_type,
        reason=reason.strip(),
        amount_paise=amount_paise,
        tax_paise=tax_paise,
        total_paise=total,
        status="posted",
        journal_id=journal.id,
        approved_by_user_id=actor_user_id,
    )
    session.add(cn)
    _audit(
        session,
        org_id,
        actor_user_id,
        f"ar_{note_type}_posted",
        "ar_credit_note",
        cn.id,
        {"total_paise": total, "journal_id": journal.id},
    )
    session.flush()
    return cn


def reverse_customer_receipt(
    session: Session,
    *,
    org_id: str,
    receipt_id: str,
    actor_user_id: str,
    reversal_date: date,
    period_id: str,
    reason: str = "Receipt bounced / reversed",
) -> CustomerReceipt:
    rcpt = session.exec(
        select(CustomerReceipt)
        .where(CustomerReceipt.org_id == org_id, CustomerReceipt.id == receipt_id)
        .with_for_update()
    ).first()
    if rcpt is None:
        raise AppError(404, "RECEIPT_NOT_FOUND", "Customer receipt not found.")
    if rcpt.status == "reversed":
        raise AppError(409, "ALREADY_REVERSED", "Receipt is already reversed.")

    allocs = list(
        session.exec(
            select(ReceiptAllocation).where(
                ReceiptAllocation.org_id == org_id,
                ReceiptAllocation.receipt_id == rcpt.id,
                ReceiptAllocation.status == "active",
            )
        ).all()
    )
    for al in allocs:
        rec = session.exec(
            select(Receivable)
            .where(Receivable.org_id == org_id, Receivable.id == al.receivable_id)
            .with_for_update()
        ).one()
        rec.allocated_receipt_paise = max(0, rec.allocated_receipt_paise - al.allocated_paise)
        _recompute_receivable_status(rec)
        session.add(rec)
        al.status = "reversed"
        session.add(al)

    if rcpt.journal_id:
        _, rev_j = reverse_journal(
            session,
            org_id=org_id,
            journal_id=rcpt.journal_id,
            actor_user_id=actor_user_id,
            reversal_date=reversal_date,
            period_id=period_id,
            description=reason,
        )
        rcpt.reversal_journal_id = rev_j.id

    cred = session.exec(
        select(CustomerCredit).where(
            CustomerCredit.org_id == org_id, CustomerCredit.source_id == rcpt.id
        )
    ).first()
    if cred is not None:
        cred.remaining_paise = 0
        cred.status = "reversed"
        session.add(cred)

    rcpt.status = "reversed"
    session.add(rcpt)
    _audit(
        session,
        org_id,
        actor_user_id,
        "customer_receipt_reversed",
        "customer_receipt",
        rcpt.id,
        {"reason": reason, "reversal_journal_id": rcpt.reversal_journal_id},
    )
    session.flush()
    return rcpt


def get_ar_aging(
    session: Session, *, org_id: str, as_of: date | None = None
) -> dict[str, Any]:
    ref_date = as_of or date.today()
    rows = list(
        session.exec(
            select(Receivable).where(Receivable.org_id == org_id, Receivable.outstanding_paise > 0)
        ).all()
    )
    cust_map = {
        c.id: c.legal_name
        for c in session.exec(select(Customer).where(Customer.org_id == org_id)).all()
    }
    buckets = {"current": 0, "1_30": 0, "31_60": 0, "61_90": 0, "90_plus": 0}
    items: list[dict[str, Any]] = []
    for r in rows:
        days = (ref_date - r.due_date).days
        if days <= 0:
            b = "current"
        elif days <= 30:
            b = "1_30"
        elif days <= 60:
            b = "31_60"
        elif days <= 90:
            b = "61_90"
        else:
            b = "90_plus"
        buckets[b] += r.outstanding_paise
        items.append(
            {
                "receivable_id": r.id,
                "customer_id": r.customer_id,
                "customer_name": cust_map.get(r.customer_id, r.customer_id),
                "ar_invoice_id": r.ar_invoice_id,
                "due_date": r.due_date.isoformat(),
                "days_overdue": max(0, days),
                "bucket": b,
                "outstanding_paise": r.outstanding_paise,
            }
        )
    return {
        "as_of": ref_date.isoformat(),
        "total_outstanding_paise": sum(buckets.values()),
        "buckets": buckets,
        "items": items,
    }


def reconcile_ar_subledger_with_gl(session: Session, *, org_id: str) -> dict[str, Any]:
    subledger_ar = sum(
        r.outstanding_paise
        for r in session.exec(select(Receivable).where(Receivable.org_id == org_id)).all()
    )
    subledger_ap = sum(
        p.outstanding_paise
        for p in session.exec(select(Payable).where(Payable.org_id == org_id)).all()
    )
    accts = _coa_by_code(session, org_id)
    ar_acct = accts.get("1200")
    ap_acct = accts.get("2100")

    def _gl_net(acct: Account | None, normal_debit: bool) -> int:
        if acct is None:
            return 0
        lines = session.exec(
            select(JournalLine)
            .join(Journal, Journal.id == JournalLine.journal_id)
            .where(
                JournalLine.org_id == org_id,
                JournalLine.account_id == acct.id,
                Journal.status.in_(["posted", "reversed"]),
            )
        ).all()
        dr = sum(ln.functional_debit_paise for ln in lines)
        cr = sum(ln.functional_credit_paise for ln in lines)
        return (dr - cr) if normal_debit else (cr - dr)

    gl_ar = _gl_net(ar_acct, normal_debit=True)
    gl_ap = _gl_net(ap_acct, normal_debit=False)
    return {
        "ar": {
            "subledger_outstanding_paise": subledger_ar,
            "gl_1200_balance_paise": gl_ar,
            "variance_paise": subledger_ar - gl_ar,
            "reconciled": subledger_ar == gl_ar,
        },
        "ap": {
            "subledger_outstanding_paise": subledger_ap,
            "gl_2100_balance_paise": gl_ap,
            "variance_paise": subledger_ap - gl_ap,
            "reconciled": subledger_ap == gl_ap,
        },
    }
