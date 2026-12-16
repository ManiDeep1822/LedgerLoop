from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlmodel import Session, select

from app.core.demo import require_synthetic_demo_org
from app.core.errors import AppError
from app.models.entities import (
    Account,
    AuditEvent,
    InputTaxCredit,
    Invoice,
    Payable,
    PayableAdjustment,
    PaymentAllocation,
    TaxCalculation,
    TDSDeduction,
    Vendor,
)
from app.services.accounting import compute_general_ledger, post_source_event
from app.services.tax import ensure_tax_rule_authorized_for_posting, prepare_tax_accounting_mapping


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


def _coa_map(session: Session, org_id: str) -> dict[str, Account]:
    accts = session.exec(select(Account).where(Account.org_id == org_id)).all()
    return {a.code: a for a in accts}


def post_approved_invoice_to_gl(
    session: Session,
    *,
    org_id: str,
    invoice_id: str,
    actor_user_id: str,
    period_id: str,
    transaction_date: date,
    allow_synthetic_demo: bool = False,
) -> tuple[Payable, str]:
    if allow_synthetic_demo:
        require_synthetic_demo_org(org_id)
    inv = session.exec(
        select(Invoice).where(Invoice.org_id == org_id, Invoice.id == invoice_id).with_for_update()
    ).first()
    if inv is None:
        raise AppError(404, "INVOICE_NOT_FOUND", "Invoice not found.")

    existing_payable = session.exec(
        select(Payable).where(Payable.org_id == org_id, Payable.invoice_id == inv.id)
    ).first()
    if existing_payable is not None:
        return existing_payable, existing_payable.posted_journal_id or ""

    if inv.approval_status != "approved":
        raise AppError(
            409,
            "INVOICE_NOT_APPROVED",
            f"Invoice approval_status is '{inv.approval_status}'; "
            "authorized approval is required before GL posting.",
        )

    gst_calc = session.exec(
        select(TaxCalculation)
        .where(
            TaxCalculation.org_id == org_id,
            TaxCalculation.invoice_id == inv.id,
            TaxCalculation.tax_domain == "gst",
        )
        .order_by(TaxCalculation.created_at.desc())
    ).first()
    tds_ded = session.exec(
        select(TDSDeduction)
        .where(TDSDeduction.org_id == org_id, TDSDeduction.invoice_id == inv.id)
        .order_by(TDSDeduction.created_at.desc())
    ).first()
    itc = session.exec(
        select(InputTaxCredit).where(
            InputTaxCredit.org_id == org_id, InputTaxCredit.invoice_id == inv.id
        )
    ).first()

    if gst_calc is not None:
        ensure_tax_rule_authorized_for_posting(
            session, org_id=org_id, calc=gst_calc, allow_synthetic_demo=allow_synthetic_demo
        )
    if tds_ded is not None:
        tds_calc = session.exec(
            select(TaxCalculation).where(
                TaxCalculation.org_id == org_id, TaxCalculation.id == tds_ded.tax_calculation_id
            )
        ).first()
        if tds_calc is not None:
            ensure_tax_rule_authorized_for_posting(
                session, org_id=org_id, calc=tds_calc, allow_synthetic_demo=allow_synthetic_demo
            )

    coa = _coa_map(session, org_id)
    exp_acct = coa.get("5200")
    ap_acct = coa.get("2100")
    in_gst_acct = coa.get("1300")
    out_gst_acct = coa.get("2200")
    tds_acct = coa.get("2300")
    if not all([exp_acct, ap_acct, in_gst_acct, out_gst_acct, tds_acct]):
        raise AppError(
            422,
            "MISSING_COA_ACCOUNTS",
            "Starter COA accounts (1300, 2100, 2200, 2300, 5200) required.",
        )

    tds_amt = tds_ded.tds_amount_paise if tds_ded else 0
    if gst_calc is not None and gst_calc.taxable_base_paise > 0:
        lines = prepare_tax_accounting_mapping(
            gst_calc=gst_calc,
            tds_ded=tds_ded,
            itc=itc,
            expense_account_id=exp_acct.id,
            ap_account_id=ap_acct.id,
            input_gst_account_id=in_gst_acct.id,
            output_gst_account_id=out_gst_acct.id,
            tds_payable_account_id=tds_acct.id,
        )
        gross_ap = gst_calc.taxable_base_paise + (
            0 if gst_calc.is_reverse_charge else gst_calc.tax_amount_paise
        )
        net_liability = max(0, gross_ap - tds_amt)
    else:
        # Clean non-tax or summary posting: DR Expense (+ Input GST), CR AP (+ TDS Payable)
        lines = [
            {
                "account_id": exp_acct.id,
                "debit_paise": inv.subtotal_paise,
                "credit_paise": 0,
                "description": f"Supplier expense {inv.invoice_number}",
                "vendor_id": inv.vendor_id,
            }
        ]
        if inv.tax_paise > 0:
            lines.append(
                {
                    "account_id": in_gst_acct.id,
                    "debit_paise": inv.tax_paise,
                    "credit_paise": 0,
                    "description": f"Input GST {inv.invoice_number}",
                    "vendor_id": inv.vendor_id,
                }
            )
        gross_ap = inv.subtotal_paise + inv.tax_paise
        net_liability = max(0, gross_ap - tds_amt)
        lines.append(
            {
                "account_id": ap_acct.id,
                "debit_paise": 0,
                "credit_paise": net_liability,
                "description": f"AP Liability {inv.invoice_number}",
                "vendor_id": inv.vendor_id,
            }
        )
        if tds_amt > 0:
            lines.append(
                {
                    "account_id": tds_acct.id,
                    "debit_paise": 0,
                    "credit_paise": tds_amt,
                    "description": f"TDS Payable {inv.invoice_number}",
                    "vendor_id": inv.vendor_id,
                }
            )

    journal, _, _ = post_source_event(
        session,
        org_id=org_id,
        actor_user_id=actor_user_id,
        source_type="ap_invoice",
        source_id=inv.id,
        idempotency_key=f"ap-inv-post-{inv.id}",
        transaction_date=transaction_date,
        period_id=period_id,
        description=f"AP Invoice {inv.invoice_number}",
        lines=lines,
        currency=inv.currency,
    )

    payable = Payable(
        id=f"PAY-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        invoice_id=inv.id,
        vendor_id=inv.vendor_id,
        currency=inv.currency,
        original_amount_paise=inv.total_paise,
        approved_amount_paise=inv.approved_amount_paise or inv.total_paise,
        posted_liability_paise=net_liability,
        tax_withheld_paise=tds_amt,
        outstanding_paise=net_liability,
        due_date=inv.due_date.date(),
        posted_journal_id=journal.id,
        status="open",
    )
    session.add(payable)
    inv.posting_status = "posted"
    inv.posted_journal_id = journal.id
    session.add(inv)
    session.flush()

    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="payable.posted_to_gl",
        entity_type="payable",
        entity_id=payable.id,
        payload={"invoice_id": inv.id, "journal_id": journal.id, "liability_paise": net_liability},
    )
    return payable, journal.id


def apply_payable_adjustment(
    session: Session,
    *,
    org_id: str,
    payable_id: str,
    actor_user_id: str,
    adjustment_type: str,
    amount_paise: int,
    period_id: str,
    transaction_date: date,
    reason: str,
) -> PayableAdjustment:
    if adjustment_type not in {"credit_note", "debit_note", "write_off"}:
        raise AppError(
            422,
            "INVALID_ADJUSTMENT_TYPE",
            "Adjustment must be credit_note, debit_note, or write_off.",
        )
    if amount_paise <= 0:
        raise AppError(422, "INVALID_AMOUNT", "Adjustment amount must be positive.")

    payable = session.exec(
        select(Payable).where(Payable.org_id == org_id, Payable.id == payable_id).with_for_update()
    ).first()
    if payable is None:
        raise AppError(404, "PAYABLE_NOT_FOUND", "Payable not found.")

    coa = _coa_map(session, org_id)
    ap_acct = coa.get("2100")
    exp_acct = coa.get("5200")
    if not ap_acct or not exp_acct:
        raise AppError(422, "MISSING_COA_ACCOUNTS", "Accounts 2100 and 5200 required.")

    if adjustment_type in {"credit_note", "write_off"}:
        if amount_paise > payable.outstanding_paise - payable.reserved_paise:
            raise AppError(
                409,
                "EXCEEDS_AVAILABLE_PAYABLE",
                "Adjustment exceeds unreserved outstanding liability.",
            )
        lines = [
            {
                "account_id": ap_acct.id,
                "debit_paise": amount_paise,
                "credit_paise": 0,
                "description": reason,
            },
            {
                "account_id": exp_acct.id,
                "debit_paise": 0,
                "credit_paise": amount_paise,
                "description": reason,
            },
        ]
        delta = -amount_paise
    else:  # debit_note increases liability
        lines = [
            {
                "account_id": exp_acct.id,
                "debit_paise": amount_paise,
                "credit_paise": 0,
                "description": reason,
            },
            {
                "account_id": ap_acct.id,
                "debit_paise": 0,
                "credit_paise": amount_paise,
                "description": reason,
            },
        ]
        delta = amount_paise

    adj_id = f"PADJ-{uuid.uuid4().hex[:10].upper()}"
    journal, _, _ = post_source_event(
        session,
        org_id=org_id,
        actor_user_id=actor_user_id,
        source_type="payable_adjustment",
        source_id=adj_id,
        idempotency_key=f"padj-{adj_id}",
        transaction_date=transaction_date,
        period_id=period_id,
        description=f"Payable {adjustment_type}: {reason}",
        lines=lines,
        currency=payable.currency,
    )

    adj = PayableAdjustment(
        id=adj_id,
        org_id=org_id,
        payable_id=payable.id,
        adjustment_type=adjustment_type,
        amount_paise=delta,
        journal_id=journal.id,
        reason=reason,
        created_by_user_id=actor_user_id,
    )
    session.add(adj)

    payable.adjustment_net_paise += delta
    payable.outstanding_paise += delta
    if payable.outstanding_paise == 0:
        payable.status = "settled"
    payable.updated_at = _utc_now()
    session.add(payable)
    return adj


def get_vendor_statement(
    session: Session,
    *,
    org_id: str,
    vendor_id: str,
) -> dict[str, Any]:
    vendor = session.exec(
        select(Vendor).where(Vendor.org_id == org_id, Vendor.id == vendor_id)
    ).first()
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", "Vendor not found.")

    payables = list(
        session.exec(
            select(Payable)
            .where(Payable.org_id == org_id, Payable.vendor_id == vendor_id)
            .order_by(Payable.created_at.desc())
        ).all()
    )
    p_ids = [p.id for p in payables]
    allocs = (
        list(
            session.exec(
                select(PaymentAllocation).where(
                    PaymentAllocation.org_id == org_id,
                    PaymentAllocation.payable_id.in_(p_ids),
                )
            ).all()
        )
        if p_ids
        else []
    )
    return {
        "vendor": {
            "id": vendor.id,
            "name": vendor.name,
            "gstin": vendor.gstin,
            "bank_account_masked": vendor.bank_account_masked,
        },
        "summary": {
            "total_posted_paise": sum(p.posted_liability_paise for p in payables),
            "total_settled_paise": sum(p.settled_paise for p in payables),
            "total_reserved_paise": sum(p.reserved_paise for p in payables),
            "total_outstanding_paise": sum(p.outstanding_paise for p in payables),
        },
        "payables": [
            {
                "id": p.id,
                "invoice_id": p.invoice_id,
                "due_date": p.due_date.isoformat(),
                "posted_liability_paise": p.posted_liability_paise,
                "settled_paise": p.settled_paise,
                "reserved_paise": p.reserved_paise,
                "outstanding_paise": p.outstanding_paise,
                "status": p.status,
            }
            for p in payables
        ],
        "allocations_count": len(allocs),
    }


def get_ap_aging(
    session: Session,
    *,
    org_id: str,
    as_of: date | None = None,
) -> dict[str, Any]:
    ref_date = as_of or date.today()
    payables = list(
        session.exec(
            select(Payable, Vendor)
            .join(Vendor, (Vendor.id == Payable.vendor_id) & (Vendor.org_id == Payable.org_id))
            .where(Payable.org_id == org_id, Payable.outstanding_paise > 0)
        ).all()
    )
    buckets = {"current": 0, "1_30": 0, "31_60": 0, "61_90": 0, "90_plus": 0}
    rows: list[dict[str, Any]] = []
    for p, v in payables:
        days_past = (ref_date - p.due_date).days
        if days_past <= 0:
            bucket = "current"
        elif days_past <= 30:
            bucket = "1_30"
        elif days_past <= 60:
            bucket = "31_60"
        elif days_past <= 90:
            bucket = "61_90"
        else:
            bucket = "90_plus"
        buckets[bucket] += p.outstanding_paise
        rows.append(
            {
                "payable_id": p.id,
                "invoice_id": p.invoice_id,
                "vendor_id": v.id,
                "vendor_name": v.name,
                "due_date": p.due_date.isoformat(),
                "days_past_due": max(0, days_past),
                "bucket": bucket,
                "outstanding_paise": p.outstanding_paise,
            }
        )
    return {
        "as_of": ref_date.isoformat(),
        "buckets_paise": buckets,
        "total_outstanding_paise": sum(buckets.values()),
        "rows": rows,
    }


def reconcile_ap_subledger_with_gl(
    session: Session,
    *,
    org_id: str,
) -> dict[str, Any]:
    coa = _coa_map(session, org_id)
    ap_acct = coa.get("2100")
    if ap_acct is None:
        raise AppError(422, "MISSING_AP_ACCOUNT", "Account 2100 Accounts Payable not found.")
    gl = compute_general_ledger(session, org_id=org_id, account_id=ap_acct.id)
    gl_ap_closing = int(gl["closing_balance_paise"])
    payables = session.exec(select(Payable).where(Payable.org_id == org_id)).all()
    subledger_total = sum(p.outstanding_paise for p in payables)
    return {
        "ap_account_code": ap_acct.code,
        "gl_closing_balance_paise": gl_ap_closing,
        "subledger_outstanding_paise": subledger_total,
        "variance_paise": subledger_total - gl_ap_closing,
        "is_reconciled": subledger_total == gl_ap_closing,
    }
