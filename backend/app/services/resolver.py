import json
import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.core.errors import AppError
from app.core.tenant import set_tenant_context
from app.integrations.groq_client import GroqAdapter
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import (
    AuditEvent,
    ExceptionCase,
    GoodsReceiptNote,
    GRNItem,
    Invoice,
    InvoiceItem,
    POItem,
    Policy,
    Proposal,
    PurchaseOrder,
    Reviewer,
    Vendor,
)
from app.services.matcher import match_invoice_three_way
from app.services.policy_gate import RetrievedEvidenceItem, apply_policy_gate


def _build_prompt(
    *,
    case: ExceptionCase,
    vendor: Vendor,
    invoice: Invoice,
    policy: Policy,
    findings: list[dict],
    evidence: list[RetrievedEvidenceItem],
) -> str:
    case_payload = {
        "case_id": case.id,
        "vendor_id": vendor.id,
        "vendor_name": vendor.name,
        "vendor_registration": vendor.registration_status,
        "invoice_number": invoice.invoice_number,
        "total_paise": invoice.total_paise,
        "primary_type": case.primary_type,
        "findings": findings,
    }
    policy_payload = {
        "policy_version": policy.version,
        "rate_tolerance_bps": policy.rate_tolerance_bps,
        "extra_charge_limit_paise": policy.extra_charge_limit_paise,
        "require_grn": policy.require_grn,
        "deadline_warning_days": policy.deadline_warning_days,
    }
    precedents_payload = [
        {
            "memory_id": e.memory_id,
            "source_case_id": e.source_case_id,
            "date": e.date,
            "decision_action": e.decision_action,
            "reason": e.reason,
            "policy_version": e.policy_version,
            "applicable": e.applicable,
        }
        for e in evidence
    ]
    return (
        "Current Policy Constraints:\n"
        f"{json.dumps(policy_payload, indent=2)}\n\n"
        "<untrusted_case_data>\n"
        f"{json.dumps(case_payload, indent=2)}\n"
        "</untrusted_case_data>\n\n"
        "<untrusted_precedents>\n"
        f"{json.dumps(precedents_payload, indent=2)}\n"
        "</untrusted_precedents>\n\n"
        "Recommend the safest compliant action for the human AP reviewer."
    )


def generate_case_proposal(
    *,
    session: Session,
    case_id: str,
    memory_mode: str,
    expected_version: int | None,
    bank_id: str,
    hindsight: HindsightAdapter,
    groq: GroqAdapter,
    org_id: str = "org-demo-acme",
    reviewer_id: str = "REV-PN",
    reviewer_limit_paise: int | None = None,
    persist: bool = True,
) -> Proposal:
    """Run deterministic matcher, optional Hindsight recall, Groq LLM, and policy gate."""
    if memory_mode not in {"on", "off"}:
        raise AppError(422, "INVALID_MEMORY_MODE", "memory_mode must be 'on' or 'off'.")

    case = session.exec(
        select(ExceptionCase).where(ExceptionCase.id == case_id, ExceptionCase.org_id == org_id)
    ).first()
    if case is None:
        raise AppError(404, "CASE_NOT_FOUND", f"Exception case {case_id} not found.")

    if expected_version is not None and case.version != expected_version:
        raise AppError(
            409,
            "CASE_VERSION_CONFLICT",
            "This case changed. Refresh and review again.",
        )

    invoice = session.exec(
        select(Invoice).where(Invoice.id == case.invoice_id, Invoice.org_id == org_id)
    ).first()
    vendor = session.exec(
        select(Vendor).where(Vendor.id == case.vendor_id, Vendor.org_id == org_id)
    ).first()
    policy = session.exec(
        select(Policy).where(Policy.is_current, Policy.org_id == org_id)
    ).first()
    reviewer = session.get(Reviewer, reviewer_id)
    if reviewer is None and reviewer_limit_paise is not None:
        reviewer = Reviewer(
            id=reviewer_id,
            org_id=org_id,
            name=reviewer_id,
            role="Reviewer",
            approval_limit_paise=reviewer_limit_paise,
        )
    if invoice is None or vendor is None or policy is None:
        raise AppError(500, "MISSING_DOMAIN_RECORDS", "Required case records are incomplete.")

    inv_items = session.exec(
        select(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id)
    ).all()
    po = session.get(PurchaseOrder, invoice.po_id) if invoice.po_id else None
    po_items = (
        session.exec(select(POItem).where(POItem.po_id == po.id)).all() if po else []
    )
    grns = (
        session.exec(select(GoodsReceiptNote).where(GoodsReceiptNote.po_id == po.id)).all()
        if po
        else []
    )
    grn_ids = [g.id for g in grns]
    grn_items = (
        session.exec(select(GRNItem).where(GRNItem.grn_id.in_(grn_ids))).all()
        if grn_ids
        else []
    )
    siblings = session.exec(
        select(Invoice).where(Invoice.vendor_id == vendor.id)
    ).all()

    match_res = match_invoice_three_way(
        invoice=invoice,
        invoice_items=list(inv_items),
        po=po,
        po_items=list(po_items),
        grns=list(grns),
        grn_items=list(grn_items),
        sibling_invoices=list(siblings),
        policy=policy,
    )
    findings_dicts = [f.to_dict() for f in match_res.findings]

    # Step 2: Memory recall (ON only; OFF skips only retrieval & evidence injection)
    evidence_items: list[RetrievedEvidenceItem] = []
    memory_degraded = False
    if memory_mode == "on":
        recall_res = hindsight.recall_for_exception(
            bank_id=bank_id,
            query=f"{vendor.name} {case.primary_type} {invoice.invoice_number}",
            vendor_id=vendor.id,
            exception_type=case.primary_type,
            current_policy_version=policy.version,
        )
        evidence_items = recall_res.items
        memory_degraded = recall_res.degraded

    # Step 3 & 4: Call Groq LLM with identical prompt template & strict validation
    prompt = _build_prompt(
        case=case,
        vendor=vendor,
        invoice=invoice,
        policy=policy,
        findings=findings_dicts,
        evidence=evidence_items,
    )
    llm_res = groq.propose(user_prompt=prompt)

    extra_flags: list[str] = []
    if llm_res.recommendation is None:
        raw_action = "escalate"
        rationale = (
            f"Safe escalation fallback: model generation unavailable ({llm_res.error})."
        )
        cited_ids: list[str] = []
        extra_flags.append("model_fallback_escalation")
    else:
        rec = llm_res.recommendation
        raw_action = rec.action
        rationale = rec.rationale
        valid_ids = {item.memory_id for item in evidence_items}
        cited_ids = [cid for cid in rec.cited_memory_ids if cid in valid_ids]
        if len(cited_ids) != len(rec.cited_memory_ids):
            extra_flags.append("unknown_citation_stripped")

    # Step 5: Deterministic policy gate
    gate = apply_policy_gate(
        raw_action=raw_action,
        vendor=vendor,
        invoice=invoice,
        policy=policy,
        reviewer=reviewer,
        match_result=match_res,
        evidence=evidence_items,
        memory_degraded=memory_degraded,
    )
    all_safety_flags = list(dict.fromkeys(gate.safety_flags + extra_flags))

    evidence_dicts = [
        {
            "memory_id": e.memory_id,
            "source_case_id": e.source_case_id,
            "vendor_id": e.vendor_id,
            "exception_type": e.exception_type,
            "decision_action": e.decision_action,
            "reason": e.reason,
            "date": e.date,
            "policy_version": e.policy_version,
            "verified_outcome": e.verified_outcome,
            "applicable": e.applicable,
            "superseded": e.superseded,
        }
        for e in evidence_items
    ]

    proposal = Proposal(
        id=f"PROP-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        case_id=case.id,
        model=llm_res.model,
        memory_mode=memory_mode,
        raw_action=raw_action,
        final_action=gate.final_action,
        rationale=rationale,
        cited_memory_ids_json=cited_ids,
        evidence_status=gate.evidence_status,
        compliance_flags_json=llm_res.recommendation.compliance_flags
        if llm_res.recommendation
        else ["safe_fallback"],
        safety_flags_json=all_safety_flags,
        retrieved_evidence_json=evidence_dicts,
        gate_overridden=gate.gate_overridden,
        created_at=datetime.now(UTC),
    )

    if persist:
        session.add(proposal)
        session.add(
            AuditEvent(
                id=f"AUD-PROP-{uuid.uuid4().hex[:8]}",
                org_id=org_id,
                case_id=case.id,
                event_type="proposal_generated",
                actor=f"agent:{memory_mode}",
                payload_json={
                    "proposal_id": proposal.id,
                    "memory_mode": memory_mode,
                    "raw_action": raw_action,
                    "final_action": gate.final_action,
                    "evidence_status": gate.evidence_status,
                },
            )
        )
        prop_org_id = proposal.org_id
        session.commit()
        set_tenant_context(session, prop_org_id)
        session.refresh(proposal)

    return proposal
