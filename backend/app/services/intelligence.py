from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.errors import AppError
from app.integrations.groq_client import GroqAdapter
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import (
    AnomalyFinding,
    AssistantQuery,
    AuditEvent,
    BankStatementLine,
    ExceptionCase,
    Invoice,
    MemoryEvent,
    Payable,
    Receivable,
    TaxCalculation,
    Vendor,
)
from app.services.memory import get_tenant_bank_id
from app.services.reconciliation import _sanitize_for_ai
from app.services.reporting import (
    compute_executive_dashboard,
    compute_profit_and_loss,
)

_INJECTION_PATTERNS = re.compile(
    r"(ignore\s+previous|system\s+prompt|drop\s+table|execute\s+sql|"
    r"post\s+journal|authorize\s+payment|bypass\s+maker)",
    re.IGNORECASE,
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _audit(
    session: Session,
    org_id: str,
    actor: str,
    event_type: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any],
) -> None:
    session.add(
        AuditEvent(
            id=f"AUD-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            actor=actor,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            payload_json=payload,
        )
    )


def record_memory_event(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    module: str,
    event_type: str,
    source_entity_type: str,
    source_entity_id: str,
    observed_problem: str,
    verified_decision: str,
    reasoning: str,
    policy_version: str = "v1",
    tax_rule_version: str | None = None,
    sync_immediately: bool = True,
) -> MemoryEvent:
    doc_id = f"mev-{module}-{source_entity_id}-{uuid.uuid4().hex[:6]}"
    ev = MemoryEvent(
        id=f"MEV-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        module=module,
        event_type=event_type,
        source_entity_type=source_entity_type,
        source_entity_id=source_entity_id,
        observed_problem=_sanitize_for_ai(observed_problem),
        verified_decision=_sanitize_for_ai(verified_decision),
        reasoning=_sanitize_for_ai(reasoning),
        policy_version=policy_version,
        tax_rule_version=tax_rule_version,
        hindsight_document_id=doc_id,
        retention_status="pending",
        supersession_status="active",
        created_by_user_id=actor_user_id,
    )
    session.add(ev)
    session.flush()
    bank_id = get_tenant_bank_id(session, org_id)

    if sync_immediately:
        adapter = HindsightAdapter(get_settings())
        if adapter.is_configured:
            try:
                adapter.bootstrap_bank(bank_id)
                content = (
                    f"[{module.upper()}] {event_type} | "
                    f"Source {source_entity_type}:{source_entity_id} | "
                    f"Problem: {ev.observed_problem} | Decision: {ev.verified_decision} | "
                    f"Reasoning: {ev.reasoning} | Policy: {policy_version}"
                )
                res = adapter.retain_resolution(
                    bank_id=bank_id,
                    document_id=doc_id,
                    content=content,
                    tags=[
                        "vendor:bank_recon" if module == "recon" else f"module:{module}",
                        f"type:{event_type}",
                        f"policy:{policy_version}",
                    ],
                    metadata={
                        "memory_event_id": ev.id,
                        "source_entity_id": source_entity_id,
                        "policy_version": policy_version,
                    },
                    retain_async=False,
                )
                if res.success:
                    ev.retention_status = "synchronized"
                    ev.hindsight_operation_id = res.operation_id or doc_id
                else:
                    ev.retention_status = "failed"
            except Exception:
                ev.retention_status = "failed"
            finally:
                adapter.close()
            session.add(ev)
            session.flush()

    _audit(
        session,
        org_id,
        actor_user_id,
        "memory_event_recorded",
        "memory_event",
        ev.id,
        {"module": module, "retention_status": ev.retention_status},
    )
    return ev


def supersede_memory_event(
    session: Session,
    *,
    org_id: str,
    event_id: str,
    actor_user_id: str,
    reason: str,
    replacement_decision: str | None = None,
) -> MemoryEvent:
    ev = session.exec(
        select(MemoryEvent).where(MemoryEvent.org_id == org_id, MemoryEvent.id == event_id)
    ).first()
    if ev is None:
        raise AppError(404, "MEMORY_EVENT_NOT_FOUND", "Memory event not found.")
    if ev.supersession_status == "superseded":
        raise AppError(409, "ALREADY_SUPERSEDED", "Memory event is already superseded.")

    new_ev: MemoryEvent | None = None
    if replacement_decision:
        new_ev = record_memory_event(
            session,
            org_id=org_id,
            actor_user_id=actor_user_id,
            module=ev.module,
            event_type=ev.event_type,
            source_entity_type=ev.source_entity_type,
            source_entity_id=ev.source_entity_id,
            observed_problem=ev.observed_problem,
            verified_decision=replacement_decision,
            reasoning=reason,
            policy_version=ev.policy_version,
            tax_rule_version=ev.tax_rule_version,
            sync_immediately=True,
        )
        # Never mark old superseded if external retention failed when Hindsight is configured
        adapter = HindsightAdapter(get_settings())
        if adapter.is_configured and new_ev.retention_status != "synchronized":
            raise AppError(
                502,
                "HINDSIGHT_CORRECTION_SYNC_FAILED",
                "Replacement memory retention failed; original event remains active.",
            )

    ev.supersession_status = "superseded"
    ev.superseded_by_id = new_ev.id if new_ev else None
    ev.updated_at = _utc_now()
    session.add(ev)
    _audit(
        session,
        org_id,
        actor_user_id,
        "memory_event_superseded",
        "memory_event",
        ev.id,
        {"reason": reason, "superseded_by_id": ev.superseded_by_id},
    )
    session.flush()
    return ev


def evaluate_policy_precedence(
    session: Session,
    *,
    org_id: str,
    current_policy_version: str,
    current_tax_rule_version: str | None = None,
) -> dict[str, Any]:
    events = list(
        session.exec(
            select(MemoryEvent)
            .where(MemoryEvent.org_id == org_id)
            .order_by(MemoryEvent.created_at.desc())
        ).all()
    )
    applicable: list[dict[str, Any]] = []
    inapplicable: list[dict[str, Any]] = []
    for ev in events:
        if ev.supersession_status == "superseded":
            inapplicable.append(
                {
                    "id": ev.id,
                    "reason": "Superseded by newer verified decision",
                    "module": ev.module,
                }
            )
        elif ev.policy_version != current_policy_version:
            inapplicable.append(
                {
                    "id": ev.id,
                    "reason": (
                        f"Stale policy {ev.policy_version} != current {current_policy_version}"
                    ),
                    "module": ev.module,
                }
            )
        elif (
            current_tax_rule_version
            and ev.tax_rule_version
            and ev.tax_rule_version != current_tax_rule_version
        ):
            inapplicable.append(
                {
                    "id": ev.id,
                    "reason": (
                        f"Outdated tax rule {ev.tax_rule_version} != {current_tax_rule_version}"
                    ),
                    "module": ev.module,
                }
            )
        else:
            applicable.append(
                {
                    "id": ev.id,
                    "module": ev.module,
                    "verified_decision": ev.verified_decision,
                    "policy_version": ev.policy_version,
                }
            )
    return {
        "precedence_order": [
            "1. Statutory Requirements",
            "2. Organization Policies",
            "3. Financial Accounting Invariants",
            "4. Approval & Maker-Checker Controls",
            "5. Hindsight Historical Experience (Advisory)",
        ],
        "applicable_precedents": applicable,
        "inapplicable_precedents": inapplicable,
    }


def scan_anomalies(session: Session, *, org_id: str) -> list[AnomalyFinding]:
    findings: list[AnomalyFinding] = []
    existing_keys = {
        (a.finding_type, a.entity_id)
        for a in session.exec(
            select(AnomalyFinding).where(AnomalyFinding.org_id == org_id)
        ).all()
    }

    # 1. Repeated vendor invoice exceptions (>= 2 cases)
    cases = list(
        session.exec(select(ExceptionCase).where(ExceptionCase.org_id == org_id)).all()
    )
    by_vendor_cases: dict[str, list[ExceptionCase]] = {}
    for c in cases:
        by_vendor_cases.setdefault(c.vendor_id, []).append(c)
    for vid, v_cases in by_vendor_cases.items():
        if len(v_cases) >= 2 and ("repeated_invoice_exceptions", vid) not in existing_keys:
            f = AnomalyFinding(
                id=f"ANM-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                finding_type="repeated_invoice_exceptions",
                severity="medium",
                entity_type="vendor",
                entity_id=vid,
                detection_method="Deterministic count >= 2 exception cases per vendor",
                explanation=f"Vendor {vid} has {len(v_cases)} recorded invoice exceptions.",
                evidence_json={"case_ids": [c.id for c in v_cases[:5]]},
                status="open",
            )
            session.add(f)
            findings.append(f)

    # 2. Unusual vendor invoice amounts (> 2x vendor average across >= 2 invoices)
    invs = list(session.exec(select(Invoice).where(Invoice.org_id == org_id)).all())
    by_vnd_inv: dict[str, list[Invoice]] = {}
    for inv in invs:
        by_vnd_inv.setdefault(inv.vendor_id, []).append(inv)
    for _vid, v_invs in by_vnd_inv.items():
        if len(v_invs) >= 2:
            avg_amt = sum(i.total_paise for i in v_invs) / len(v_invs)
            for inv in v_invs:
                if (
                    avg_amt > 0
                    and inv.total_paise > (avg_amt * 2)
                    and ("unusual_invoice_amount", inv.id) not in existing_keys
                ):
                    f = AnomalyFinding(
                        id=f"ANM-{uuid.uuid4().hex[:10].upper()}",
                        org_id=org_id,
                        finding_type="unusual_invoice_amount",
                        severity="high",
                        entity_type="invoice",
                        entity_id=inv.id,
                        detection_method="Statistical threshold: invoice total > 2x vendor mean",
                        explanation=(
                            f"Invoice {inv.invoice_number} ({inv.total_paise} paise) exceeds "
                            f"2x vendor mean ({int(avg_amt)} paise). Review required."
                        ),
                        evidence_json={
                            "invoice_total": inv.total_paise,
                            "vendor_mean": int(avg_amt),
                        },
                        status="open",
                    )
                    session.add(f)
                    findings.append(f)

    # 3. Overdue receivables spike
    today = date.today()
    overdue_recs = [
        r
        for r in session.exec(select(Receivable).where(Receivable.org_id == org_id)).all()
        if r.outstanding_paise > 0 and r.due_date < today
    ]
    for r in overdue_recs:
        if ("overdue_receivable", r.id) not in existing_keys:
            f = AnomalyFinding(
                id=f"ANM-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                finding_type="overdue_receivable",
                severity="medium",
                entity_type="receivable",
                entity_id=r.id,
                detection_method="Deterministic due_date < today with outstanding_paise > 0",
                explanation=f"Receivable {r.id} is overdue since {r.due_date.isoformat()}.",
                evidence_json={
                    "outstanding_paise": r.outstanding_paise,
                    "due_date": r.due_date.isoformat(),
                },
                status="open",
            )
            session.add(f)
            findings.append(f)

    # 4. Tax discrepancies
    tax_calcs = [
        t
        for t in session.exec(select(TaxCalculation).where(TaxCalculation.org_id == org_id)).all()
        if t.status in {"unsupported", "pending_ca_review"} or abs(t.difference_paise) > 100
    ]
    for tc in tax_calcs:
        if ("tax_discrepancy", tc.id) not in existing_keys:
            f = AnomalyFinding(
                id=f"ANM-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                finding_type="tax_discrepancy",
                severity="high" if tc.status == "unsupported" else "medium",
                entity_type="tax_calculation",
                entity_id=tc.id,
                detection_method="Deterministic tax variance > 100 paise or unsupported/CA review",
                explanation=(
                    f"Tax calculation {tc.id} status={tc.status}, diff={tc.difference_paise}."
                ),
                evidence_json={"status": tc.status, "difference_paise": tc.difference_paise},
                status="open",
            )
            session.add(f)
            findings.append(f)

    session.flush()
    return findings


def answer_financial_question(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    question: str,
    from_date: date | None = None,
    to_date: date | None = None,
) -> AssistantQuery:
    clean_q = question.strip()
    if not clean_q:
        raise AppError(422, "EMPTY_QUESTION", "Question cannot be empty.")

    injection_detected = bool(_INJECTION_PATTERNS.search(clean_q))
    end_d = to_date or date.today()
    default_start = date(end_d.year, 4, 1) if end_d.month >= 4 else date(end_d.year - 1, 4, 1)
    start_d = from_date or default_start

    dash = compute_executive_dashboard(session, org_id=org_id, from_date=start_d, to_date=end_d)
    pl_res = compute_profit_and_loss(session, org_id=org_id, from_date=start_d, to_date=end_d)
    pl = pl_res["primary"]
    kpis = dash["kpis"]

    unmatched_lines = list(
        session.exec(
            select(BankStatementLine).where(
                BankStatementLine.org_id == org_id,
                BankStatementLine.recon_status.in_(["unmatched", "suggested_match"]),
            )
        ).all()
    )
    open_cases = list(
        session.exec(select(ExceptionCase).where(ExceptionCase.org_id == org_id)).all()
    )
    vnd_map = {
        v.id: v.name for v in session.exec(select(Vendor).where(Vendor.org_id == org_id)).all()
    }
    payables = list(
        session.exec(
            select(Payable).where(Payable.org_id == org_id, Payable.outstanding_paise > 0)
        ).all()
    )
    receivables = list(
        session.exec(
            select(Receivable).where(Receivable.org_id == org_id, Receivable.outstanding_paise > 0)
        ).all()
    )

    citations: list[dict[str, Any]] = [
        {"type": "report", "id": "executive_dashboard", "period": f"{start_d}..{end_d}"},
        {"type": "report", "id": "profit_and_loss", "net_profit_paise": pl["net_profit_paise"]},
    ]
    for c in open_cases[:3]:
        citations.append(
            {
                "type": "exception_case",
                "id": c.id,
                "vendor": vnd_map.get(c.vendor_id, c.vendor_id),
                "primary_type": c.primary_type,
            }
        )
    for ln in unmatched_lines[:3]:
        citations.append({"type": "bank_statement_line", "id": ln.id, "desc": ln.description})

    # Recall active Hindsight memory events (local DB + Hindsight Cloud)
    mem_events = list(
        session.exec(
            select(MemoryEvent)
            .where(MemoryEvent.org_id == org_id, MemoryEvent.supersession_status == "active")
            .order_by(MemoryEvent.created_at.desc())
        ).all()
    )[:5]
    hs_ids = [m.hindsight_document_id for m in mem_events]

    facts_block = (
        f"Financial Facts ({start_d} to {end_d}): "
        f"Revenue={kpis['revenue_paise']} paise, Expenses={kpis['expenses_paise']} paise, "
        f"Net Profit={kpis['net_profit_paise']} paise, Cash={kpis['cash_balance_paise']} paise, "
        f"Open AP={kpis['outstanding_payables_paise']} paise ({len(payables)} items), "
        f"Open AR={kpis['outstanding_receivables_paise']} paise ({len(receivables)} items), "
        f"Unmatched Bank Lines={len(unmatched_lines)}, Open Exceptions={len(open_cases)}."
    )
    precedent_block = (
        "Historical Precedent: "
        + (
            "; ".join(f"[{m.id}] {m.module}: {m.verified_decision}" for m in mem_events)
            if mem_events
            else "No active Hindsight precedents recorded yet."
        )
    )

    model_used = "deterministic"
    synthesized: str | None = None
    if not injection_detected:
        groq = GroqAdapter(get_settings())
        synthesized, model_used = groq.synthesize_financial_answer(
            system_prompt=(
                "You are LedgerLoop's read-only financial analyst. Use ONLY the verified "
                "deterministic facts and historical precedents provided. Separate Financial Facts, "
                "Historical Precedent, and Advisory Recommendations. Never invent numbers or "
                "propose executing payments or SQL."
            ),
            user_prompt=f"Question: {clean_q}\n\n{facts_block}\n{precedent_block}",
        )

    if not synthesized:
        guard = (
            "\n\n> **Security Notice:** Untrusted instruction patterns in query were ignored; "
            "only read-only deterministic facts are shown."
            if injection_detected
            else ""
        )
        synthesized = (
            f"### Financial Facts\n{facts_block}\n\n"
            f"### Historical Precedent\n{precedent_block}\n\n"
            f"### Advisory Recommendation\n"
            f"Review {len(open_cases)} exception cases and {len(unmatched_lines)} unmatched bank "
            f"lines in the respective workspaces before period close.{guard}"
        )

    aq = AssistantQuery(
        id=f"ASQ-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        actor_user_id=actor_user_id,
        question=_sanitize_for_ai(clean_q),
        answer_markdown=synthesized,
        citations_json=citations,
        hindsight_memory_ids=hs_ids,
        model_used=model_used,
    )
    session.add(aq)
    session.flush()
    return aq
