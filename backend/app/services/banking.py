from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import encrypt_mfa_secret
from app.models.entities import (
    Account,
    AuditEvent,
    BankAccount,
    BankStatement,
    BankStatementLine,
)

_IFSC_PATTERN = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _mask_acct(num: str) -> str:
    clean = num.strip()
    if len(clean) <= 4:
        return "****"
    return f"{'*' * max(4, len(clean) - 4)}{clean[-4:]}"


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


def serialize_bank_account(b: BankAccount) -> dict[str, Any]:
    return {
        "id": b.id,
        "org_id": b.org_id,
        "account_code": b.account_code,
        "bank_name": b.bank_name,
        "account_number_masked": b.account_number_masked,
        "ifsc_code": b.ifsc_code,
        "currency": b.currency,
        "gl_account_id": b.gl_account_id,
        "opening_balance_paise": b.opening_balance_paise,
        "status": b.status,
        "has_pending_change": b.pending_change_json is not None,
        "maker_user_id": b.maker_user_id,
        "checker_user_id": b.checker_user_id,
        "change_approved_at": b.change_approved_at.isoformat() if b.change_approved_at else None,
        "created_at": b.created_at.isoformat(),
    }


def create_bank_account(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    account_code: str,
    bank_name: str,
    account_number: str,
    ifsc_code: str,
    currency: str = "INR",
    gl_account_id: str | None = None,
    opening_balance_paise: int = 0,
) -> BankAccount:
    code = account_code.strip().upper()
    if not code:
        raise AppError(422, "INVALID_ACCOUNT_CODE", "Bank account code is required.")
    if session.exec(
        select(BankAccount).where(BankAccount.org_id == org_id, BankAccount.account_code == code)
    ).first():
        raise AppError(409, "DUPLICATE_BANK_ACCOUNT", f"Bank account {code} already exists.")

    ifsc = ifsc_code.strip().upper()
    if not _IFSC_PATTERN.match(ifsc):
        raise AppError(
            422, "INVALID_IFSC", "IFSC must match 11-character format (e.g. HDFC0000123)."
        )
    clean_num = account_number.strip()
    if len(clean_num) < 6:
        raise AppError(422, "INVALID_ACCOUNT_NUMBER", "Account number must be at least 6 digits.")

    gl_id = gl_account_id
    if not gl_id:
        acct = session.exec(
            select(Account).where(Account.org_id == org_id, Account.code == "1100")
        ).first()
        if acct is None:
            raise AppError(422, "MISSING_GL_ACCOUNT", "GL account 1100 (Bank) not found.")
        gl_id = acct.id
    else:
        acct = session.exec(
            select(Account).where(Account.org_id == org_id, Account.id == gl_id)
        ).first()
        if acct is None or not acct.is_postable:
            raise AppError(
                422, "INVALID_GL_ACCOUNT", "Associated GL account must exist & be postable."
            )

    acct_obj = BankAccount(
        id=f"BNK-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        account_code=code,
        bank_name=bank_name.strip(),
        account_number_masked=_mask_acct(clean_num),
        account_number_encrypted=encrypt_mfa_secret(clean_num, get_settings()),
        ifsc_code=ifsc,
        currency=currency.strip().upper() or "INR",
        gl_account_id=gl_id,
        opening_balance_paise=opening_balance_paise,
        status="active",
        maker_user_id=actor_user_id,
    )
    session.add(acct_obj)
    _audit(
        session,
        org_id,
        actor_user_id,
        "bank_account_created",
        "bank_account",
        acct_obj.id,
        {"account_code": code, "bank_name": acct_obj.bank_name, "ifsc": ifsc},
    )
    session.flush()
    return acct_obj


def request_bank_account_change(
    session: Session,
    *,
    org_id: str,
    bank_account_id: str,
    maker_user_id: str,
    account_number: str | None = None,
    ifsc_code: str | None = None,
    bank_name: str | None = None,
) -> BankAccount:
    acct = session.exec(
        select(BankAccount)
        .where(BankAccount.org_id == org_id, BankAccount.id == bank_account_id)
        .with_for_update()
    ).first()
    if acct is None:
        raise AppError(404, "BANK_ACCOUNT_NOT_FOUND", "Bank account not found.")

    pending: dict[str, Any] = {}
    if account_number:
        clean = account_number.strip()
        if len(clean) < 6:
            raise AppError(422, "INVALID_ACCOUNT_NUMBER", "Account number too short.")
        pending["account_number_masked"] = _mask_acct(clean)
        pending["account_number_encrypted"] = encrypt_mfa_secret(clean, get_settings())
    if ifsc_code:
        ifsc = ifsc_code.strip().upper()
        if not _IFSC_PATTERN.match(ifsc):
            raise AppError(422, "INVALID_IFSC", "Invalid IFSC format.")
        pending["ifsc_code"] = ifsc
    if bank_name:
        pending["bank_name"] = bank_name.strip()
    if not pending:
        raise AppError(422, "NO_CHANGE_SPECIFIED", "Provide at least one field to update.")

    acct.pending_change_json = pending
    acct.status = "pending_change"
    acct.maker_user_id = maker_user_id
    acct.updated_at = _utc_now()
    session.add(acct)
    _audit(
        session,
        org_id,
        maker_user_id,
        "bank_account_change_requested",
        "bank_account",
        acct.id,
        {"fields": sorted(pending.keys())},
    )
    session.flush()
    return acct


def approve_bank_account_change(
    session: Session,
    *,
    org_id: str,
    bank_account_id: str,
    checker_user_id: str,
) -> BankAccount:
    acct = session.exec(
        select(BankAccount)
        .where(BankAccount.org_id == org_id, BankAccount.id == bank_account_id)
        .with_for_update()
    ).first()
    if acct is None:
        raise AppError(404, "BANK_ACCOUNT_NOT_FOUND", "Bank account not found.")
    if acct.pending_change_json is None:
        raise AppError(409, "NO_PENDING_CHANGE", "No pending bank account change to approve.")
    if acct.maker_user_id == checker_user_id:
        raise AppError(
            403,
            "MAKER_CHECKER_VIOLATION",
            "Maker cannot approve their own bank account change.",
        )

    pending = acct.pending_change_json
    if "account_number_masked" in pending:
        acct.account_number_masked = pending["account_number_masked"]
        acct.account_number_encrypted = pending["account_number_encrypted"]
    if "ifsc_code" in pending:
        acct.ifsc_code = pending["ifsc_code"]
    if "bank_name" in pending:
        acct.bank_name = pending["bank_name"]
    acct.pending_change_json = None
    acct.status = "active"
    acct.checker_user_id = checker_user_id
    acct.change_approved_at = _utc_now()
    acct.updated_at = _utc_now()
    session.add(acct)
    _audit(
        session,
        org_id,
        checker_user_id,
        "bank_account_change_approved",
        "bank_account",
        acct.id,
        {"ifsc_code": acct.ifsc_code, "account_number_masked": acct.account_number_masked},
    )
    session.flush()
    return acct


def _to_paise(val: str) -> int:
    s = (val or "").strip().replace(",", "")
    if not s:
        return 0
    return int((Decimal(s) * 100).quantize(Decimal("1")))


def import_bank_statement_csv(
    session: Session,
    *,
    org_id: str,
    bank_account_id: str,
    actor_user_id: str,
    filename: str,
    csv_bytes: bytes,
    opening_balance_paise: int | None = None,
    closing_balance_paise: int | None = None,
    adapter_code: str = "generic_csv",
) -> BankStatement:
    acct = session.exec(
        select(BankAccount).where(BankAccount.org_id == org_id, BankAccount.id == bank_account_id)
    ).first()
    if acct is None:
        raise AppError(404, "BANK_ACCOUNT_NOT_FOUND", "Bank account not found.")

    sha256 = hashlib.sha256(csv_bytes).hexdigest()
    dup = session.exec(
        select(BankStatement).where(
            BankStatement.org_id == org_id,
            BankStatement.bank_account_id == bank_account_id,
            BankStatement.sha256 == sha256,
        )
    ).first()
    if dup is not None:
        raise AppError(
            409,
            "DUPLICATE_STATEMENT_IMPORT",
            f"Statement with identical checksum already imported ({dup.id}).",
        )

    text_body = csv_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text_body))
    if not reader.fieldnames:
        stmt = BankStatement(
            id=f"BSTMT-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            bank_account_id=bank_account_id,
            adapter_code=adapter_code,
            filename=filename,
            sha256=sha256,
            period_start=date.today(),
            period_end=date.today(),
            opening_balance_paise=opening_balance_paise or 0,
            closing_balance_paise=closing_balance_paise or 0,
            line_count=0,
            status="quarantined",
            validation_notes="Empty or missing CSV header.",
            imported_by_user_id=actor_user_id,
        )
        session.add(stmt)
        session.flush()
        return stmt

    norm_fields = {f.strip().lower() for f in reader.fieldnames if f}
    if "txn_date" not in norm_fields or "description" not in norm_fields:
        stmt = BankStatement(
            id=f"BSTMT-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            bank_account_id=bank_account_id,
            adapter_code=adapter_code,
            filename=filename,
            sha256=sha256,
            period_start=date.today(),
            period_end=date.today(),
            opening_balance_paise=opening_balance_paise or 0,
            closing_balance_paise=closing_balance_paise or 0,
            line_count=0,
            status="quarantined",
            validation_notes="Required columns txn_date and description missing.",
            imported_by_user_id=actor_user_id,
        )
        session.add(stmt)
        session.flush()
        return stmt

    parsed_rows: list[dict[str, Any]] = []
    parse_errors: list[str] = []
    for idx, raw in enumerate(reader, start=1):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        try:
            t_date = date.fromisoformat(row["txn_date"])
            v_date = date.fromisoformat(row["value_date"]) if row.get("value_date") else t_date
            debit_p = _to_paise(row.get("debit", "0"))
            credit_p = _to_paise(row.get("credit", "0"))
            if debit_p < 0 or credit_p < 0 or (debit_p > 0 and credit_p > 0):
                raise ValueError("Invalid debit/credit pair")
            run_bal = _to_paise(row["running_balance"]) if row.get("running_balance") else None
            parsed_rows.append(
                {
                    "line_number": idx,
                    "txn_date": t_date,
                    "value_date": v_date,
                    "description": row.get("description", ""),
                    "debit_paise": debit_p,
                    "credit_paise": credit_p,
                    "reference": row.get("reference", ""),
                    "utr": row.get("utr", ""),
                    "running_balance_paise": run_bal,
                }
            )
        except Exception as exc:
            parse_errors.append(f"Row {idx}: {exc}")

    if not parsed_rows or parse_errors:
        stmt = BankStatement(
            id=f"BSTMT-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            bank_account_id=bank_account_id,
            adapter_code=adapter_code,
            filename=filename,
            sha256=sha256,
            period_start=date.today(),
            period_end=date.today(),
            opening_balance_paise=opening_balance_paise or 0,
            closing_balance_paise=closing_balance_paise or 0,
            line_count=0,
            status="quarantined",
            validation_notes="; ".join(parse_errors) or "No transaction rows found.",
            imported_by_user_id=actor_user_id,
        )
        session.add(stmt)
        session.flush()
        return stmt

    # Validate arithmetic continuity when opening & closing or running balances are provided
    ob = opening_balance_paise if opening_balance_paise is not None else 0
    net_delta = sum(r["credit_paise"] - r["debit_paise"] for r in parsed_rows)
    expected_cb = ob + net_delta
    cb = closing_balance_paise if closing_balance_paise is not None else expected_cb
    quarantine_reason = ""
    if closing_balance_paise is not None and opening_balance_paise is not None:
        if expected_cb != closing_balance_paise:
            quarantine_reason = (
                f"Continuity mismatch: opening {ob} + net {net_delta} = {expected_cb}, "
                f"declared closing {closing_balance_paise}."
            )
    if not quarantine_reason and opening_balance_paise is not None:
        running = ob
        for r in parsed_rows:
            running += r["credit_paise"] - r["debit_paise"]
            if r["running_balance_paise"] is not None and r["running_balance_paise"] != running:
                quarantine_reason = (
                    f"Row {r['line_number']} running balance {r['running_balance_paise']} "
                    f"!= computed {running}."
                )
                break

    stmt = BankStatement(
        id=f"BSTMT-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        bank_account_id=bank_account_id,
        adapter_code=adapter_code,
        filename=filename,
        sha256=sha256,
        period_start=min(r["txn_date"] for r in parsed_rows),
        period_end=max(r["txn_date"] for r in parsed_rows),
        opening_balance_paise=ob,
        closing_balance_paise=cb,
        line_count=len(parsed_rows),
        status="quarantined" if quarantine_reason else "imported",
        validation_notes=quarantine_reason or "Validated",
        imported_by_user_id=actor_user_id,
    )
    session.add(stmt)
    session.flush()

    if stmt.status == "quarantined":
        _audit(
            session,
            org_id,
            actor_user_id,
            "bank_statement_quarantined",
            "bank_statement",
            stmt.id,
            {"reason": quarantine_reason},
        )
        return stmt

    # Preserve all legitimate lines (even same-date+amount) while flagging duplicate candidates
    for r in parsed_rows:
        fp = hashlib.sha256(
            f"{bank_account_id}|{r['txn_date']}|{r['debit_paise']}|{r['credit_paise']}|{r['reference']}|{r['utr']}".encode()
        ).hexdigest()[:24]
        prior = session.exec(
            select(BankStatementLine).where(
                BankStatementLine.org_id == org_id,
                BankStatementLine.bank_account_id == bank_account_id,
                BankStatementLine.fingerprint == fp,
            )
        ).first()
        session.add(
            BankStatementLine(
                id=f"BSL-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                statement_id=stmt.id,
                bank_account_id=bank_account_id,
                line_number=r["line_number"],
                txn_date=r["txn_date"],
                value_date=r["value_date"],
                description=r["description"],
                debit_paise=r["debit_paise"],
                credit_paise=r["credit_paise"],
                currency=acct.currency,
                reference=r["reference"],
                utr=r["utr"],
                running_balance_paise=r["running_balance_paise"],
                recon_status="unmatched",
                matched_paise=0,
                duplicate_candidate_of_id=prior.id if prior else None,
                fingerprint=fp,
            )
        )
    _audit(
        session,
        org_id,
        actor_user_id,
        "bank_statement_imported",
        "bank_statement",
        stmt.id,
        {"line_count": len(parsed_rows), "sha256": sha256[:12]},
    )
    session.flush()
    return stmt
