from __future__ import annotations

import csv
import io
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.core.auth import (
    AuthContext,
    get_tenant_session,
    require_csrf,
    require_roles,
)
from app.core.errors import AppError
from app.core.security import ALL_ROLES
from app.core.tenant import set_tenant_context
from app.models.entities import (
    BankStatementLine,
    CustomerReceipt,
    PaymentItem,
    ReconciliationAllocation,
    ReconciliationDecision,
    ReconciliationMatch,
)
from app.services.reconciliation import (
    confirm_reconciliation_match,
    create_manual_reconciliation_match,
    get_reconciliation_summary,
    recall_reconciliation_precedents,
    reject_reconciliation_match,
    run_reconciliation_matching,
    unmatch_reconciliation_match,
)

router = APIRouter(tags=["reconciliation"])
LEAD_ROLES = ("AP_LEAD", "CONTROLLER", "FINANCE_ADMIN")
ADMIN_ROLES = ("CONTROLLER", "FINANCE_ADMIN")


class RunMatchingIn(BaseModel):
    bank_account_id: str
    statement_id: str | None = None
    date_tolerance_days: int = Field(default=5, ge=0, le=30)
    amount_tolerance_paise: int = Field(default=0, ge=0)


class ManualAllocIn(BaseModel):
    statement_line_id: str
    target_type: str  # payment_item | customer_receipt | bank_fee | internal_transfer
    target_id: str
    allocated_paise: int = Field(gt=0)


class ManualMatchIn(BaseModel):
    bank_account_id: str
    match_type: str = "one_to_one"
    allocations: list[ManualAllocIn]
    explanation: str = ""
    hindsight_memory_id: str | None = None


class ConfirmMatchIn(BaseModel):
    period_id: str | None = None
    reason: str = "Confirmed by authorized reviewer"


class RejectMatchIn(BaseModel):
    reason: str = "Rejected by reviewer"


class UnmatchIn(BaseModel):
    reversal_date: date
    period_id: str | None = None
    reason: str = "Unmatched by authorized reviewer"


@router.get("/reconciliation/lines")
def list_recon_workspace_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    bank_account_id: str | None = None,
) -> dict[str, Any]:
    q = select(BankStatementLine).where(BankStatementLine.org_id == auth.org_id)
    if bank_account_id:
        q = q.where(BankStatementLine.bank_account_id == bank_account_id)
    lines = list(session.exec(q.order_by(BankStatementLine.txn_date.desc())).all())
    receipts = list(
        session.exec(
            select(CustomerReceipt).where(
                CustomerReceipt.org_id == auth.org_id, CustomerReceipt.status == "posted"
            )
        ).all()
    )
    payment_items = list(
        session.exec(
            select(PaymentItem).where(
                PaymentItem.org_id == auth.org_id,
                PaymentItem.status.in_(["exported", "settlement_pending", "settled"]),
            )
        ).all()
    )
    matches = list(
        session.exec(
            select(ReconciliationMatch)
            .where(ReconciliationMatch.org_id == auth.org_id)
            .order_by(ReconciliationMatch.created_at.desc())
        ).all()
    )
    return {
        "lines": [
            {
                "id": ln.id,
                "statement_id": ln.statement_id,
                "bank_account_id": ln.bank_account_id,
                "txn_date": ln.txn_date.isoformat(),
                "description": ln.description,
                "debit_paise": ln.debit_paise,
                "credit_paise": ln.credit_paise,
                "reference": ln.reference,
                "utr": ln.utr,
                "recon_status": ln.recon_status,
                "matched_paise": ln.matched_paise,
                "duplicate_candidate_of_id": ln.duplicate_candidate_of_id,
            }
            for ln in lines
        ],
        "candidates": {
            "customer_receipts": [
                {
                    "id": r.id,
                    "receipt_number": r.receipt_number,
                    "receipt_date": r.receipt_date.isoformat(),
                    "amount_paise": r.amount_paise,
                    "utr_reference": r.utr_reference,
                    "journal_id": r.journal_id,
                }
                for r in receipts
            ],
            "payment_items": [
                {
                    "id": p.id,
                    "payment_reference": p.payment_reference,
                    "allocated_paise": p.allocated_paise,
                    "status": p.status,
                }
                for p in payment_items
            ],
        },
        "matches": [
            {
                "id": m.id,
                "bank_account_id": m.bank_account_id,
                "match_type": m.match_type,
                "match_category": m.match_category,
                "status": m.status,
                "confidence_score": str(m.confidence_score),
                "total_statement_paise": m.total_statement_paise,
                "explanation": m.explanation,
                "hindsight_memory_id": m.hindsight_memory_id,
                "journal_id": m.journal_id,
            }
            for m in matches
        ],
    }


@router.get("/reconciliation/matches/{match_id}")
def get_match_detail_route(
    match_id: str,
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    m = session.exec(
        select(ReconciliationMatch).where(
            ReconciliationMatch.org_id == auth.org_id, ReconciliationMatch.id == match_id
        )
    ).first()
    if m is None:
        raise AppError(404, "MATCH_NOT_FOUND", "Reconciliation match not found.")
    allocs = list(
        session.exec(
            select(ReconciliationAllocation).where(
                ReconciliationAllocation.org_id == auth.org_id,
                ReconciliationAllocation.match_id == m.id,
            )
        ).all()
    )
    decisions = list(
        session.exec(
            select(ReconciliationDecision)
            .where(
                ReconciliationDecision.org_id == auth.org_id,
                ReconciliationDecision.match_id == m.id,
            )
            .order_by(ReconciliationDecision.created_at.desc())
        ).all()
    )
    first_ln = (
        session.exec(
            select(BankStatementLine).where(
                BankStatementLine.org_id == auth.org_id,
                BankStatementLine.id == allocs[0].statement_line_id,
            )
        ).first()
        if allocs
        else None
    )
    precedents = (
        recall_reconciliation_precedents(
            session,
            org_id=auth.org_id,
            description=first_ln.description,
            amount_paise=first_ln.credit_paise or first_ln.debit_paise,
        )
        if first_ln
        else []
    )
    return {
        "match": {
            "id": m.id,
            "bank_account_id": m.bank_account_id,
            "match_type": m.match_type,
            "match_category": m.match_category,
            "status": m.status,
            "confidence_score": str(m.confidence_score),
            "total_statement_paise": m.total_statement_paise,
            "total_ledger_paise": m.total_ledger_paise,
            "variance_paise": m.variance_paise,
            "explanation": m.explanation,
            "hindsight_memory_id": m.hindsight_memory_id,
            "journal_id": m.journal_id,
            "reversal_journal_id": m.reversal_journal_id,
        },
        "allocations": [
            {
                "id": a.id,
                "statement_line_id": a.statement_line_id,
                "target_type": a.target_type,
                "target_id": a.target_id,
                "allocated_paise": a.allocated_paise,
                "status": a.status,
            }
            for a in allocs
        ],
        "decisions": [
            {
                "id": d.id,
                "action": d.action,
                "reason": d.reason,
                "hindsight_retained": d.hindsight_retained,
                "actor_user_id": d.actor_user_id,
                "created_at": d.created_at.isoformat(),
            }
            for d in decisions
        ],
        "precedents": precedents,
    }


@router.post("/reconciliation/run")
def run_matching_route(
    body: RunMatchingIn,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    res = run_reconciliation_matching(
        session,
        org_id=auth.org_id,
        bank_account_id=body.bank_account_id,
        actor_user_id=auth.user_id,
        statement_id=body.statement_id,
        date_tolerance_days=body.date_tolerance_days,
        amount_tolerance_paise=body.amount_tolerance_paise,
    )
    session.commit()
    return res


@router.post("/reconciliation/matches", status_code=201)
def create_manual_match_route(
    body: ManualMatchIn,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    m = create_manual_reconciliation_match(
        session,
        org_id=auth.org_id,
        bank_account_id=body.bank_account_id,
        actor_user_id=auth.user_id,
        match_type=body.match_type,
        allocations=[a.model_dump() for a in body.allocations],
        explanation=body.explanation,
        hindsight_memory_id=body.hindsight_memory_id,
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(m)
    return {
        "id": m.id,
        "match_type": m.match_type,
        "match_category": m.match_category,
        "status": m.status,
    }


@router.post("/reconciliation/matches/{match_id}/confirm")
def confirm_match_route(
    match_id: str,
    body: ConfirmMatchIn,
    auth: Annotated[AuthContext, Depends(require_roles(*ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    m = confirm_reconciliation_match(
        session,
        org_id=auth.org_id,
        match_id=match_id,
        actor_user_id=auth.user_id,
        period_id=body.period_id,
        reason=body.reason,
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(m)
    return {
        "id": m.id,
        "status": m.status,
        "match_category": m.match_category,
        "journal_id": m.journal_id,
        "hindsight_memory_id": m.hindsight_memory_id,
    }


@router.post("/reconciliation/matches/{match_id}/reject")
def reject_match_route(
    match_id: str,
    body: RejectMatchIn,
    auth: Annotated[AuthContext, Depends(require_roles(*LEAD_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    m = reject_reconciliation_match(
        session,
        org_id=auth.org_id,
        match_id=match_id,
        actor_user_id=auth.user_id,
        reason=body.reason,
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(m)
    return {"id": m.id, "status": m.status}


@router.post("/reconciliation/matches/{match_id}/unmatch")
def unmatch_route(
    match_id: str,
    body: UnmatchIn,
    auth: Annotated[AuthContext, Depends(require_roles(*ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    m = unmatch_reconciliation_match(
        session,
        org_id=auth.org_id,
        match_id=match_id,
        actor_user_id=auth.user_id,
        reversal_date=body.reversal_date,
        period_id=body.period_id,
        reason=body.reason,
    )
    session.commit()
    set_tenant_context(session, auth.org_id)
    session.refresh(m)
    return {
        "id": m.id,
        "status": m.status,
        "reversal_journal_id": m.reversal_journal_id,
    }


@router.get("/reconciliation/summary")
def recon_summary_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    return get_reconciliation_summary(session, org_id=auth.org_id)


@router.get("/reports/bank-reconciliation")
def bank_recon_report_route(
    auth: Annotated[AuthContext, Depends(require_roles(*ALL_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    format: str = "json",
) -> Any:
    summary = get_reconciliation_summary(session, org_id=auth.org_id)
    unmatched = list(
        session.exec(
            select(BankStatementLine).where(
                BankStatementLine.org_id == auth.org_id,
                BankStatementLine.recon_status.in_(
                    ["unmatched", "suggested_match", "partially_matched"]
                ),
            )
        ).all()
    )
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Line ID", "Date", "Description", "Debit", "Credit", "Status"])
        for ln in unmatched:
            w.writerow(
                [
                    ln.id,
                    ln.txn_date.isoformat(),
                    ln.description,
                    ln.debit_paise,
                    ln.credit_paise,
                    ln.recon_status,
                ]
            )
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="bank-reconciliation-report.csv"'
            },
        )
    return {
        "summary": summary,
        "unmatched_lines": [
            {
                "id": ln.id,
                "txn_date": ln.txn_date.isoformat(),
                "description": ln.description,
                "debit_paise": ln.debit_paise,
                "credit_paise": ln.credit_paise,
                "recon_status": ln.recon_status,
            }
            for ln in unmatched
        ],
    }
