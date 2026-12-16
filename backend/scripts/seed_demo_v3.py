"""Opt-in, isolated, transaction-backed demo. Never edits v1/v2 or real tenants.

Run as a module from backend: python -m scripts.seed_demo_v3 --dry-run.
Each trade lot commits atomically; deterministic identifiers make reruns resumable.
Amounts are integer paise. No inventory/depreciation engine is implied.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import random
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.tenant import set_tenant_context
from app.integrations.clamav import ClamAVScanner
from app.integrations.storage import S3StorageAdapter
from app.models.entities import (
    ARInvoice,
    BankAccount,
    BankStatement,
    CustomerReceipt,
    Document,
    DocumentJob,
    DocumentVersion,
    ExceptionCase,
    GoodsReceiptNote,
    GRNItem,
    Invoice,
    InvoiceItem,
    Journal,
    JournalLine,
    Organization,
    POItem,
    PurchaseOrder,
)
from app.services.accounting import create_account, create_draft_journal, post_journal
from app.services.approvals import decide_approval_step, submit_invoice_for_approval
from app.services.banking import create_bank_account, import_bank_statement_csv
from app.services.extractor import extract_document_fields
from app.services.payables import post_approved_invoice_to_gl
from app.services.payments import (
    authorize_payment_batch,
    create_payment_batch,
    export_payment_batch_csv,
    record_settlement_evidence,
    submit_payment_batch,
)
from app.services.receivables import (
    approve_ar_invoice,
    compute_ar_invoice_tax,
    create_ar_invoice,
    recognize_ar_invoice_revenue,
    record_customer_receipt,
)
from app.services.reporting import compute_balance_sheet, compute_profit_and_loss
from app.services.tax import calculate_invoice_gst
from scripts.demo_seed.customers import ensure_customers
from scripts.demo_seed.documents import WATERMARK, _build_minimal_pdf
from scripts.demo_seed.organization import ensure_demo_organizations
from scripts.demo_seed.reference_data import ensure_reference_data
from scripts.demo_seed.vendors import ensure_vendors

ORG = "org-demo-acme-v3"
SLUG = "acme-distribution-demo-v3"
VERSION = "2026.12.16-v3"
AS_OF = date(2026, 12, 16)


def money(paise: int) -> str:
    return format(Decimal(paise) / 100, ".2f")


def trade_spec(index: int) -> dict:
    """20 directly fulfilled IT hardware lots/month; 20% gross margin."""
    month = 4 + (index - 1) // 20
    day = 1 + ((index - 1) % 20) // 2
    cost = (24_000 + (index % 5) * 500) * 100
    qty = 20
    return {
        "date": date(2026, month, day),
        "qty": qty,
        "unit_cost": cost,
        "unit_sale": cost * 5 // 4,
        "base": cost * qty,
        "description": "Business mini-PC hardware, HSN 8471 [SYNTHETIC DEMO]",
    }


class Demo:
    def __init__(self, session, settings, info, ref):
        self.s, self.settings, self.info, self.ref = session, settings, info, ref
        self.accounts = ref["accounts"]
        self.storage = S3StorageAdapter(settings)
        self.scanner = ClamAVScanner(settings)
        self.admin = info["admin_user_id"]
        self.maker = info["clerk_user_id"]
        self.checker = info["checker_user_id"]

    def period(self, dt):
        return next(p.id for p in self.ref["periods"] if p.start_date <= dt <= p.end_date)

    def commit(self):
        self.s.commit()
        set_tenant_context(self.s, ORG)

    def journal(self, key, dt, description, entries, kind="manual"):
        existing = self.s.exec(
            select(Journal).where(Journal.org_id == ORG, Journal.idempotency_key == key)
        ).first()
        if existing:
            return existing
        journal, _ = create_draft_journal(
            self.s,
            org_id=ORG,
            user_id=self.maker,
            transaction_date=dt,
            period_id=self.period(dt),
            description=description,
            journal_type=kind,
            currency="INR",
            idempotency_key=key,
            lines=[
                {
                    "account_id": self.accounts[code].id,
                    "debit_paise": debit,
                    "credit_paise": credit,
                    "description": description,
                }
                for code, debit, credit in entries
            ],
        )
        posted, _ = post_journal(
            self.s,
            org_id=ORG,
            journal_id=journal.id,
            posted_by_user_id=self.admin,
            require_maker_checker=True,
        )
        return posted

    def document(self, key, entity_type, entity_id, lines):
        doc_id = f"DOC-V3-{key}"
        existing = self.s.exec(
            select(Document).where(Document.org_id == ORG, Document.id == doc_id)
        ).first()
        if existing:
            return existing
        raw = _build_minimal_pdf([WATERMARK, f"Seed {VERSION}", *lines])
        scan = self.scanner.scan_bytes(raw)
        if scan.status != "clean":
            raise RuntimeError(f"ClamAV did not clear {doc_id}: {scan.status}")
        extracted = extract_document_fields(raw, "application/pdf", f"{doc_id}.pdf")
        stored = self.storage.put_bytes(
            org_id=ORG, doc_id=doc_id, version=1, data=raw, content_type="application/pdf"
        )
        doc = Document(
            id=doc_id,
            org_id=ORG,
            entity_type=entity_type,
            entity_id=entity_id,
            filename=f"{doc_id}.pdf",
            content_type="application/pdf",
            size_bytes=len(raw),
            sha256_hash=stored.sha256,
            storage_bucket=stored.bucket,
            storage_key=stored.key,
            scan_status="clean",
            pipeline_status="awaiting_verification",
            extraction_method=extracted.method,
            extraction_confidence=extracted.confidence,
            extracted_json=extracted.extracted,
            validation_findings_json=extracted.findings,
            uploaded_by_user_id=self.admin,
        )
        self.s.add(doc)
        self.s.flush()
        self.s.add(
            DocumentVersion(
                id=f"DV-V3-{key}",
                org_id=ORG,
                document_id=doc_id,
                version_number=1,
                sha256_hash=stored.sha256,
                storage_key=stored.key,
                size_bytes=len(raw),
                uploaded_by_user_id=self.admin,
            )
        )
        self.s.add(
            DocumentJob(
                id=f"DJ-V3-{key}",
                org_id=ORG,
                document_id=doc_id,
                status="completed",
                attempts=1,
                idempotency_key=f"v3:{key}:1",
            )
        )
        return doc

    def trade(self, index, vendor, customer):
        key = f"{index:04d}"
        if self.s.exec(
            select(ARInvoice).where(
                ARInvoice.org_id == ORG, ARInvoice.invoice_number == f"V3-SAL-{key}"
            )
        ).first():
            return
        spec = trade_spec(index)
        dt, base = spec["date"], spec["base"]
        stamp = datetime(dt.year, dt.month, dt.day, 10, tzinfo=UTC)
        tax = base * 18 // 100  # Exact comparison against seeded, unapproved synthetic tax fixture.
        po = PurchaseOrder(
            id=f"PO-V3-{key}",
            org_id=ORG,
            vendor_id=vendor.id,
            po_number=f"V3-PO-{key}",
            status="received",
            total_paise=base + tax,
            tax_paise=tax,
            issued_at=stamp,
            issued_by_user_id=self.maker,
            created_at=stamp,
            notes=f"Direct fulfilment lot {key}; no warehoused inventory",
        )
        self.s.add(po)
        self.s.flush()
        self.s.add(
            POItem(
                id=f"POI-V3-{key}",
                org_id=ORG,
                po_id=po.id,
                line_ref="L1",
                description=spec["description"],
                ordered_qty=spec["qty"],
                received_qty=spec["qty"],
                unit_price_paise=spec["unit_cost"],
                tax_bps=1800,
            )
        )
        grn = GoodsReceiptNote(
            id=f"GRN-V3-{key}",
            org_id=ORG,
            po_id=po.id,
            grn_number=f"V3-GRN-{key}",
            accepted_date=stamp,
            created_at=stamp,
            notes=f"Synthetic delivery confirmation for customer lot {key}",
        )
        self.s.add(grn)
        self.s.flush()
        self.s.add(
            GRNItem(
                id=f"GRNI-V3-{key}",
                org_id=ORG,
                grn_id=grn.id,
                line_ref="L1",
                received_qty=spec["qty"],
            )
        )
        inv = Invoice(
            id=f"INV-V3-{key}",
            org_id=ORG,
            vendor_id=vendor.id,
            po_id=po.id,
            invoice_number=f"V3-SUP-{key}",
            normalized_invoice_number=f"v3-sup-{key}",
            invoice_date=stamp,
            due_date=stamp + timedelta(days=30),
            subtotal_paise=base,
            tax_paise=tax,
            total_paise=base + tax,
            tax_review_status="pending_ca_review",
            department="operations",
            created_at=stamp,
        )
        self.s.add(inv)
        self.s.flush()
        self.s.add(
            InvoiceItem(
                id=f"II-V3-{key}",
                org_id=ORG,
                invoice_id=inv.id,
                line_ref="L1",
                description=spec["description"],
                qty=spec["qty"],
                unit_price_paise=spec["unit_cost"],
                tax_paise=tax,
            )
        )
        self.s.flush()
        calc = calculate_invoice_gst(
            self.s,
            org_id=ORG,
            invoice_id=inv.id,
            actor_user_id=self.admin,
            hsn_sac_code="8471",
            place_of_supply_state="36",
        )
        if calc.status == "unsupported" or calc.tax_amount_paise != tax:
            raise RuntimeError(f"Tax fixture mismatch for {inv.id}")
        approval = submit_invoice_for_approval(
            self.s, org_id=ORG, invoice_id=inv.id, actor_user_id=self.maker
        )
        approval = decide_approval_step(
            self.s,
            org_id=ORG,
            instance_id=approval.id,
            actor_user_id=self.checker,
            actor_role="AP_LEAD",
            decision="approved",
            comment="Synthetic PO/delivery/invoice totals verified; CA review pending",
        )
        if approval.status == "pending":
            decide_approval_step(
                self.s,
                org_id=ORG,
                instance_id=approval.id,
                actor_user_id=self.admin,
                actor_role="CONTROLLER",
                decision="approved",
                comment="Isolated synthetic demonstration only; not statutory approval",
            )
        payable, _ = post_approved_invoice_to_gl(
            self.s,
            org_id=ORG,
            invoice_id=inv.id,
            actor_user_id=self.admin,
            period_id=self.period(dt),
            transaction_date=dt,
            allow_synthetic_demo=True,
        )
        self.document(
            f"SUP-{key}",
            "invoice",
            inv.id,
            [
                f"Invoice Number: {inv.invoice_number}",
                f"Date: {dt}",
                f"Purchase Order: {po.po_number}",
                spec["description"],
                f"Quantity: {spec['qty']}; unit price INR: {money(spec['unit_cost'])}",
                f"Subtotal INR: {money(base)}",
                f"Tax INR: {money(tax)}",
                f"Total INR: {money(base + tax)}",
            ],
        )

        sale = create_ar_invoice(
            self.s,
            org_id=ORG,
            actor_user_id=self.maker,
            customer_id=customer.id,
            invoice_number=f"V3-SAL-{key}",
            invoice_date=dt,
            due_date=dt + timedelta(days=21),
            hsn_sac_code="8471",
            place_of_supply_state="36",
            items=[
                {
                    "description": f"{spec['description']} / fulfilled by {inv.invoice_number}",
                    "qty": spec["qty"],
                    "unit_price_paise": spec["unit_sale"],
                    "tax_bps": 1800,
                }
            ],
            override_credit_limit=False,
        )
        if sale.subtotal_paise != base * 5 // 4:
            raise RuntimeError("Sales quantity/price does not match the fulfilled purchase lot")
        result = compute_ar_invoice_tax(
            self.s,
            org_id=ORG,
            ar_invoice_id=sale.id,
            actor_user_id=self.admin,
            allow_synthetic_demo=True,
        )
        if result["status"] != "calculated":
            raise RuntimeError(f"Sales tax was not calculated for {sale.id}")
        approve_ar_invoice(self.s, org_id=ORG, ar_invoice_id=sale.id, approver_user_id=self.admin)
        recognize_ar_invoice_revenue(
            self.s,
            org_id=ORG,
            ar_invoice_id=sale.id,
            actor_user_id=self.admin,
            period_id=self.period(dt),
            transaction_date=dt,
            allow_synthetic_demo=True,
        )
        self.journal(
            f"v3-cogs-{key}",
            dt,
            f"Direct fulfilment cost: {inv.invoice_number} -> {sale.invoice_number} [DEMO]",
            [("5190", base, 0), ("5200", 0, base)],
        )
        self.document(
            f"SAL-{key}",
            "ar_invoice",
            sale.id,
            [
                f"Invoice Number: {sale.invoice_number}",
                f"Date: {dt}",
                f"Supplier source: {inv.invoice_number}; delivery: {grn.grn_number}",
                f"Subtotal INR: {money(sale.subtotal_paise)}",
                f"Tax INR: {money(sale.tax_paise)}",
                f"Total INR: {money(sale.total_paise)}",
            ],
        )
        if dt + timedelta(days=21) <= AS_OF:
            from app.models.entities import Receivable

            rec = self.s.exec(
                select(Receivable).where(
                    Receivable.org_id == ORG, Receivable.ar_invoice_id == sale.id
                )
            ).one()
            # Two documented late-paying lots stay overdue; every 10th receipt is partial.
            if index not in (1, 2):
                amount = sale.total_paise * 3 // 4 if index % 10 == 0 else sale.total_paise
                record_customer_receipt(
                    self.s,
                    org_id=ORG,
                    actor_user_id=self.maker,
                    customer_id=customer.id,
                    receipt_number=f"V3-RCPT-{key}",
                    receipt_date=dt + timedelta(days=21),
                    amount_paise=amount,
                    period_id=self.period(dt + timedelta(days=21)),
                    reference=f"V3RC{key}",
                    utr_reference=f"V3RC{key}",
                    payment_method="neft",
                    allocations=[{"receivable_id": rec.id, "allocated_paise": amount}],
                    idempotency_key=f"v3-receipt-{key}",
                )
        if dt + timedelta(days=30) <= AS_OF:
            amount = (
                payable.outstanding_paise * 3 // 4 if index % 10 == 0 else payable.outstanding_paise
            )
            batch, items = create_payment_batch(
                self.s,
                org_id=ORG,
                maker_user_id=self.maker,
                currency="INR",
                items=[
                    {
                        "payable_id": payable.id,
                        "amount_paise": amount,
                        "idempotency_key": f"v3-pay-{key}",
                    }
                ],
            )
            submit_payment_batch(self.s, org_id=ORG, batch_id=batch.id, actor_user_id=self.maker)
            authorize_payment_batch(
                self.s, org_id=ORG, batch_id=batch.id, checker_user_id=self.checker
            )
            export_payment_batch_csv(
                self.s, org_id=ORG, batch_id=batch.id, actor_user_id=self.maker
            )
            settle_date = dt + timedelta(days=30)
            evidence = self.document(
                f"PAY-{key}",
                "payment_batch",
                batch.id,
                [
                    "SYNTHETIC BANK CONFIRMATION - no real payment",
                    f"Date: {settle_date}",
                    f"Batch: {batch.id}; Item: {items[0].id}",
                    f"Invoice: {inv.invoice_number}",
                    f"Reference: V3PAY{key}",
                    f"Confirmed INR: {money(amount)}",
                ],
            )
            record_settlement_evidence(
                self.s,
                org_id=ORG,
                batch_id=batch.id,
                payment_item_id=items[0].id,
                verifier_user_id=self.admin,
                settlement_date=settle_date,
                utr_reference=f"V3PAY{key}",
                confirmed_amount_paise=amount,
                period_id=self.period(settle_date),
                evidence_document_id=evidence.id,
                evidence_type="bank_confirmation",
                evidence_note="Synthetic confirmation item, amount and date verified",
            )
        self.commit()

    def bank_statement(self):
        bank = self.s.exec(select(BankAccount).where(BankAccount.org_id == ORG)).first()
        if bank is None:
            bank = create_bank_account(
                self.s,
                org_id=ORG,
                actor_user_id=self.admin,
                account_code="V3-OPERATING",
                bank_name="Fictional Operating Bank [DEMO]",
                ifsc_code="DEMO0000301",
                account_number="990000003001",
                gl_account_id=self.accounts["1100"].id,
                opening_balance_paise=0,
                currency="INR",
            )
            self.commit()
        if self.s.exec(select(BankStatement).where(BankStatement.org_id == ORG)).first():
            return
        rows = self.s.exec(
            select(JournalLine, Journal)
            .join(Journal, Journal.id == JournalLine.journal_id)
            .where(
                Journal.org_id == ORG,
                JournalLine.org_id == ORG,
                JournalLine.account_id == self.accounts["1100"].id,
                Journal.status.in_(["posted", "reversed"]),
            )
            .order_by(Journal.transaction_date, Journal.journal_number, JournalLine.line_number)
        ).all()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "txn_date",
                "value_date",
                "description",
                "reference",
                "utr",
                "debit",
                "credit",
                "running_balance",
            ]
        )
        balance = 0
        from app.models.entities import SettlementEvidence

        settlements = {
            x.journal_id: x.utr_reference
            for x in self.s.exec(
                select(SettlementEvidence).where(SettlementEvidence.org_id == ORG)
            ).all()
        }
        receipts = {
            x.journal_id: x.utr_reference
            for x in self.s.exec(select(CustomerReceipt).where(CustomerReceipt.org_id == ORG)).all()
        }
        for line, journal in rows:
            balance += line.functional_debit_paise - line.functional_credit_paise
            if balance < 0:
                raise RuntimeError("Model creates unfunded cash outflow")
            reference = (
                settlements.get(journal.id) or receipts.get(journal.id) or journal.journal_number
            )
            writer.writerow(
                [
                    journal.transaction_date,
                    journal.transaction_date,
                    journal.description,
                    reference,
                    reference,
                    money(line.functional_credit_paise),
                    money(line.functional_debit_paise),
                    money(balance),
                ]
            )
        import_bank_statement_csv(
            self.s,
            org_id=ORG,
            actor_user_id=self.admin,
            bank_account_id=bank.id,
            opening_balance_paise=0,
            closing_balance_paise=balance,
            csv_bytes=buf.getvalue().encode(),
            filename="v3-posted-cash-evidence.csv",
        )
        self.commit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    if args.dry_run:
        costs = sum(trade_spec(i)["base"] for i in range(1, 181))
        print(
            json.dumps(
                {
                    "org_id": ORG,
                    "slug": SLUG,
                    "version": VERSION,
                    "trade_lots": 180,
                    "direct_cost_paise": costs,
                    "revenue_paise": costs * 5 // 4,
                    "gross_margin_pct": 20,
                    "scope": "Direct-fulfilled IT hardware; no inventory engine",
                }
            )
        )
        return
    if not args.confirm or settings.app_env == "production":
        raise SystemExit("Requires --confirm and a non-production environment")
    engine = create_db_engine()
    with Session(engine) as s:
        # Prevent two seed processes from interleaving the same deterministic lot.
        s.execute(text("SELECT pg_advisory_lock(20261216, 3)"))
        org = s.exec(select(Organization).where(Organization.slug == SLUG)).first()
        if org is None:
            s.add(Organization(id=ORG, name="Acme Distribution Pvt. Ltd. - DEMO v3", slug=SLUG))
            s.commit()
        elif org.id != ORG or "DEMO" not in org.name:
            raise SystemExit("Refusing unexpected organization identity")
        info = ensure_demo_organizations(s, settings=settings, primary_slug=SLUG)
        ref = ensure_reference_data(s, org_id=ORG, actor_user_id=info["admin_user_id"])
        if "5190" not in ref["accounts"]:
            ref["accounts"]["5190"] = create_account(
                s,
                org_id=ORG,
                actor_user_id=info["admin_user_id"],
                code="5190",
                name="Direct cost - fulfilled IT hardware lots",
                account_type="expense",
                normal_balance="debit",
                is_postable=True,
            )
        demo = Demo(s, settings, info, ref)
        demo.commit()
        vendors = [
            v
            for v in ensure_vendors(s, org_id=ORG, count=120, rng=random.Random(42))
            if v.active and v.registration_status == "registered"
        ]
        customers = [
            c
            for c in ensure_customers(s, org_id=ORG, count=250, rng=random.Random(43))
            if c.credit_limit_paise >= 250_000_000
        ]
        # A funded distributor with no fabricated opening stock or AP/AR.
        demo.journal(
            "v3-opening",
            date(2026, 4, 1),
            "Opening financing and equipment [DEMO]",
            [
                ("1100", 2_500_000_000, 0),
                ("1500", 850_000_000, 0),
                ("1510", 250_000_000, 0),
                ("1450", 150_000_000, 0),
                ("3300", 0, 1_000_000_000),
                ("3100", 0, 1_750_000_000),
                ("2500", 0, 1_000_000_000),
            ],
            "opening_balance",
        )
        demo.commit()
        for index in range(1, 181):
            demo.trade(
                index, vendors[(index - 1) % len(vendors)], customers[(index - 1) % len(customers)]
            )
            if index % 20 == 0:
                print(f"Verified trade lots through {index}/180", flush=True)
        # Documented monthly obligations, not repeated random overhead batches.
        for month in range(4, 13):
            dt = date(2026, month, 15 if month == 12 else 28)
            for code, name, amount in [
                ("5230", "Rent", 2_000_000),
                ("5240", "Salaries", 5_000_000),
                ("5250", "Utilities", 500_000),
                ("5310", "Logistics", 1_000_000),
                ("5270", "Insurance", 500_000),
                ("5330", "Professional fees", 500_000),
                ("5280", "Maintenance", 500_000),
            ]:
                amount *= 10  # Monthly total INR 10 lakh, nine months INR 90 lakh.
                key = f"v3-opex-{month}-{code}"
                j = demo.journal(
                    key,
                    dt,
                    f"{name}, month {month} [DEMO]",
                    [(code, amount, 0), ("1100", 0, amount)],
                )
                demo.document(
                    key,
                    "journal",
                    j.id,
                    [
                        f"Synthetic {name} voucher",
                        f"Date: {dt}",
                        f"Journal: {j.journal_number}",
                        f"Amount INR: {money(amount)}",
                        "Simplified gross operating expense; no input-tax claim on this voucher",
                    ],
                )
            demo.commit()
        # Genuine unresolved missing-delivery cases, with no payable/revenue posting.
        for index in range(1, 21):
            key = f"PENDING-{index:03d}"
            if s.exec(
                select(Invoice).where(Invoice.org_id == ORG, Invoice.id == f"INV-V3-{key}")
            ).first():
                continue
            vendor = vendors[(index - 1) % len(vendors)]
            stamp = datetime(2026, 12, 14, 10, tzinfo=UTC)
            po = PurchaseOrder(
                id=f"PO-V3-{key}",
                org_id=ORG,
                vendor_id=vendor.id,
                po_number=f"V3-PO-{key}",
                status="issued",
                total_paise=1180000,
                tax_paise=180000,
                issued_at=stamp,
                created_at=stamp,
            )
            s.add(po)
            s.flush()
            s.add(
                POItem(
                    id=f"POI-V3-{key}",
                    org_id=ORG,
                    po_id=po.id,
                    line_ref="L1",
                    description="IT hardware awaiting delivery [DEMO]",
                    ordered_qty=1,
                    received_qty=0,
                    unit_price_paise=1000000,
                    tax_bps=1800,
                )
            )
            inv = Invoice(
                id=f"INV-V3-{key}",
                org_id=ORG,
                vendor_id=vendor.id,
                po_id=po.id,
                invoice_number=f"V3-SUP-{key}",
                normalized_invoice_number=f"v3-sup-{key}".lower(),
                invoice_date=stamp,
                due_date=stamp + timedelta(days=30),
                subtotal_paise=1000000,
                tax_paise=180000,
                total_paise=1180000,
                exception_status="open",
                tax_review_status="pending_ca_review",
                created_at=stamp,
            )
            s.add(inv)
            s.flush()
            s.add(
                InvoiceItem(
                    id=f"II-V3-{key}",
                    org_id=ORG,
                    invoice_id=inv.id,
                    line_ref="L1",
                    description="IT hardware awaiting delivery [DEMO]",
                    qty=1,
                    unit_price_paise=1000000,
                    tax_paise=180000,
                )
            )
            s.add(
                ExceptionCase(
                    id=f"EXC-V3-{index:03d}",
                    org_id=ORG,
                    invoice_id=inv.id,
                    vendor_id=vendor.id,
                    primary_type="missing_grn",
                    severity="high",
                    status="open",
                    findings_json=[
                        {
                            "type": "missing_grn",
                            "severity": "high",
                            "message": (
                                "No goods receipt exists; hold approval pending delivery evidence"
                            ),
                            "po_id": po.id,
                        }
                    ],
                    created_at=stamp,
                )
            )
            demo.document(
                key,
                "invoice",
                inv.id,
                [
                    f"Invoice Number: {inv.invoice_number}",
                    "Date: 2026-12-14",
                    "Total INR: 11800.00",
                    "Delivery not yet evidenced",
                ],
            )
            demo.commit()
        demo.bank_statement()
        print(
            json.dumps(
                {
                    "version": VERSION,
                    "org_id": ORG,
                    "balance_sheet": compute_balance_sheet(s, org_id=ORG, as_of=AS_OF)["primary"],
                    "profit_loss": compute_profit_and_loss(
                        s, org_id=ORG, from_date=date(2026, 4, 1), to_date=AS_OF
                    )["primary"],
                },
                default=str,
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
