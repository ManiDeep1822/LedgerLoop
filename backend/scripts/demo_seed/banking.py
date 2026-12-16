from __future__ import annotations

import csv
import io
import random
from datetime import date

from sqlmodel import Session, select

from app.core.tenant import set_tenant_context
from app.models.entities import (
    Account,
    BankAccount,
    BankStatement,
    BankStatementLine,
    CustomerReceipt,
    PaymentItem,
)
from app.services.banking import create_bank_account, import_bank_statement_csv


def ensure_banking_and_statements(
    session: Session,
    *,
    org_id: str,
    accounts: dict[str, Account],
    receipts: list[CustomerReceipt],
    admin_user_id: str,
    target_lines: int,
    rng: random.Random,
) -> dict[str, object]:
    """Create 4 fictional bank accounts and import ~3,500 statement lines."""
    set_tenant_context(session, org_id)
    existing_accts = session.exec(select(BankAccount).where(BankAccount.org_id == org_id)).all()
    existing_lines = session.exec(
        select(BankStatementLine).where(BankStatementLine.org_id == org_id)
    ).all()
    if len(existing_accts) >= 4 and len(existing_lines) >= target_lines:
        return {"bank_accounts": existing_accts, "lines": existing_lines}

    bank_specs = [
        (
            "BNK-HDFC-HYD",
            "HDFC Bank — Hyderabad Operations (DEMO)",
            "DEMO0000101",
            "990000001001",
            "1101",
            450_000_000,
        ),
        (
            "BNK-ICICI-BLR",
            "ICICI Bank — Bengaluru Collections (DEMO)",
            "DEMO0000202",
            "990000002002",
            "1102",
            250_000_000,
        ),
        (
            "BNK-AXIS-PAY",
            "Axis Bank — Vendor Payouts (DEMO)",
            "DEMO0000303",
            "990000003003",
            "1103",
            200_000_000,
        ),
        (
            "BNK-SBI-TAX",
            "State Bank of India — Tax Escrow (DEMO)",
            "DEMO0000404",
            "990000004004",
            "1104",
            100_000_000,
        ),
    ]
    bank_accounts: list[BankAccount] = list(existing_accts)
    if len(bank_accounts) < 4:
        for bcode, bname, ifsc, num, gl_code, ob_paise in bank_specs:
            ba = create_bank_account(
                session,
                org_id=org_id,
                actor_user_id=admin_user_id,
                account_code=bcode,
                bank_name=bname,
                ifsc_code=ifsc,
                account_number=num,
                gl_account_id=accounts[gl_code].id,
                opening_balance_paise=ob_paise,
                currency="INR",
            )
            bank_accounts.append(ba)
        session.commit()
        set_tenant_context(session, org_id)

    # Build statement rows linked to receipts, payments, charges, transfers, & unmatched
    payment_items = session.exec(
        select(PaymentItem).where(PaymentItem.org_id == org_id, PaymentItem.status == "settled")
    ).all()

    rows_per_bank: list[list[dict]] = [[], [], [], []]
    # 1. Customer receipts -> Bank 1 (ICICI Collections) & Bank 0 (HDFC)
    for idx, rcpt in enumerate(receipts):
        b_idx = 1 if idx % 3 != 0 else 0
        rows_per_bank[b_idx].append(
            {
                "date": rcpt.receipt_date,
                "desc": f"NEFT CR {rcpt.receipt_number} {rcpt.reference}",
                "ref": rcpt.utr_reference or rcpt.receipt_number,
                "utr": rcpt.utr_reference or f"UTRRC{idx:07d}",
                "debit": 0,
                "credit": rcpt.amount_paise,
            }
        )
    # 2. Settled supplier payments -> Bank 2 (Axis Payouts) & Bank 0 (HDFC)
    for idx, pi in enumerate(payment_items):
        b_idx = 2 if idx % 3 != 0 else 0
        rows_per_bank[b_idx].append(
            {
                "date": date(
                    2026, 4 + (idx % 9), min(16 if 4 + (idx % 9) == 12 else 28, 1 + (idx % 28))
                ),
                "desc": f"RTGS DR SUPPLIER PAY {pi.id}",
                "ref": pi.payment_reference or pi.id,
                "utr": pi.payment_reference or f"UTRPAY{idx:06d}",
                "debit": pi.allocated_paise,
                "credit": 0,
            }
        )

    # 3. Pad with bank charges, internal transfers, & unmatched items to reach target_lines
    current_total = sum(len(r) for r in rows_per_bank)
    pad_idx = 0
    while current_total < target_lines:
        pad_idx += 1
        b_idx = pad_idx % 4
        m = 4 + (pad_idx % 9)
        d = min(16 if m == 12 else 28, 1 + ((pad_idx * 5) % 28))
        dt = date(2026, m, d)
        if pad_idx % 6 == 0:
            desc = f"INTERNAL FUND TRANSFER TRF-{pad_idx:05d}"
            dr, cr = (50_000_00, 0) if b_idx == 1 else (0, 50_000_00)
        elif pad_idx % 4 == 0:
            desc = f"BANK SERVICE CHARGES & NEFT FEE #{pad_idx:05d}"
            dr, cr = rng.randint(150_00, 2_500_00), 0
        elif pad_idx % 5 == 0:
            desc = f"UNMATCHED DIRECT CREDIT REF-{pad_idx:05d}"
            dr, cr = 0, rng.randint(12_000_00, 85_000_00)
        else:
            desc = f"POS / CLEARING SETTLEMENT #{pad_idx:05d}"
            dr, cr = 0, rng.randint(5_000_00, 45_000_00)
        rows_per_bank[b_idx].append(
            {
                "date": dt,
                "desc": desc,
                "ref": f"STMTREF-{pad_idx:06d}",
                "utr": f"UTRST{pad_idx:07d}",
                "debit": dr,
                "credit": cr,
            }
        )
        current_total += 1

    # Import CSV per bank account with exact running balances (skip if already imported)
    imported_bank_ids = {
        st.bank_account_id
        for st in session.exec(
            select(BankStatement).where(
                BankStatement.org_id == org_id, BankStatement.status != "quarantined"
            )
        ).all()
    }
    for b_idx, ba in enumerate(bank_accounts[:4]):
        if ba.id in imported_bank_ids:
            continue
        b_rows = sorted(rows_per_bank[b_idx], key=lambda x: x["date"])
        if not b_rows:
            continue
        opening = bank_specs[b_idx][5]
        running = opening
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(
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
        for row in b_rows:
            running = running + row["credit"] - row["debit"]
            w.writerow(
                [
                    row["date"].isoformat(),
                    row["date"].isoformat(),
                    row["desc"],
                    row["ref"],
                    row["utr"],
                    f"{row['debit'] / 100:.2f}",
                    f"{row['credit'] / 100:.2f}",
                    f"{running / 100:.2f}",
                ]
            )
        import_bank_statement_csv(
            session,
            org_id=org_id,
            actor_user_id=admin_user_id,
            bank_account_id=ba.id,
            opening_balance_paise=opening,
            closing_balance_paise=running,
            csv_bytes=buf.getvalue().encode("utf-8"),
            filename=f"demo_stmt_{ba.id}.csv",
        )
        session.commit()
        set_tenant_context(session, org_id)

    all_lines = session.exec(
        select(BankStatementLine).where(BankStatementLine.org_id == org_id)
    ).all()
    return {"bank_accounts": bank_accounts, "lines": all_lines}
