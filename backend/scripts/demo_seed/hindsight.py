from __future__ import annotations

from sqlmodel import Session, select

from app.core.config import Settings
from app.core.tenant import set_tenant_context
from app.integrations.groq_client import GroqAdapter
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import ExceptionCase, MemoryEvent, Vendor
from app.services.benchmark import run_fair_evaluation
from app.services.intelligence import record_memory_event, supersede_memory_event
from app.services.resolver import generate_case_proposal

MEMORY_PATTERNS = [
    (
        "ap_exception",
        "rate_variance",
        "approve_within_contract",
        "Fuel/freight surcharge <=2.5% approved with contract addendum.",
    ),
    (
        "ap_exception",
        "missing_grn",
        "request_grn_before_pay",
        "Hold payment until warehouse manager uploads signed GRN.",
    ),
    (
        "ap_exception",
        "possible_duplicate",
        "reject_duplicate_invoice",
        "Reject duplicate invoice matching prior settled UTR.",
    ),
    (
        "tax",
        "tax_discrepancy",
        "require_gstr2b_match",
        "Verify HSN/SAC and GSTR-2B credit availability prior to ITC claim.",
    ),
    (
        "reconciliation",
        "bank_charge",
        "post_to_bank_charges_5400",
        "Map recurring NEFT/RTGS bank fee <= ₹500 to GL 5400.",
    ),
    (
        "procurement",
        "partial_delivery",
        "split_invoice_by_grn",
        "Allow partial payable posting strictly up to verified GRN quantity.",
    ),
]


def ensure_hindsight_memories(
    session: Session,
    *,
    settings: Settings,
    org_id: str,
    bank_id: str,
    vendors: list[Vendor],
    exceptions: list[ExceptionCase],
    target_count: int,
    admin_user_id: str,
    with_external_ai: bool = False,
) -> dict[str, object]:
    """Seed ~150 structured MemoryEvent records + optional live Hindsight cycle."""
    set_tenant_context(session, org_id)
    existing = session.exec(select(MemoryEvent).where(MemoryEvent.org_id == org_id)).all()
    if len(existing) >= target_count:
        return {
            "memory_events": len(existing),
            "hindsight_retained": 0,
            "live_cycle": "already_present",
        }

    hs = HindsightAdapter(settings)
    if with_external_ai and hs.is_configured:
        hs.bootstrap_bank(bank_id, name="Acme Distribution Demo Institutional Memory")

    retained_live = 0
    created_events: list[MemoryEvent] = list(existing)

    for idx in range(len(existing) + 1, target_count + 1):
        mod, ev_type, decision, reasoning = MEMORY_PATTERNS[(idx - 1) % len(MEMORY_PATTERNS)]
        v = vendors[(idx - 1) % len(vendors)]
        exc = exceptions[(idx - 1) % len(exceptions)] if exceptions else None
        hindsight_mid = None

        # Retain a focused batch (<= 25) to Hindsight Cloud when opted in (quota-safe)
        if with_external_ai and hs.is_configured and idx <= 25:
            res = hs.retain_resolution(
                bank_id=bank_id,
                document_id=f"demo-mem-{org_id}-{idx:04d}",
                content=(
                    f"Demo Verified Decision | Vendor {v.name} ({v.id}) | Module {mod} | "
                    f"Type {ev_type} | Decision {decision} | Reasoning: {reasoning}"
                ),
                tags=[f"vendor:{v.id}", f"type:{ev_type}", "policy:POL-2026-Q3-DEMO"],
                metadata={
                    "org_id": org_id,
                    "vendor_id": v.id,
                    "exception_type": ev_type,
                    "decision_action": decision,
                    "policy_version": "POL-2026-Q3-DEMO",
                    "synthetic_demo": "true",
                },
                retain_async=False,
            )
            if getattr(res, "success", getattr(res, "ok", False)):
                retained_live += 1
                hindsight_mid = getattr(res, "memory_id", None)

        ev = record_memory_event(
            session,
            org_id=org_id,
            actor_user_id=admin_user_id,
            module=mod,
            event_type=ev_type,
            source_entity_type="exception_case" if exc else "vendor",
            source_entity_id=exc.id if exc else v.id,
            observed_problem=f"Observed {ev_type} for {v.name} [DEMO]",
            verified_decision=decision,
            reasoning=reasoning,
            policy_version="POL-2026-Q3-DEMO" if idx > 15 else "POL-2026-Q1-LEGACY",
            sync_immediately=False,
        )
        if hindsight_mid:
            ev.hindsight_memory_id = hindsight_mid
            session.add(ev)
        created_events.append(ev)
        if idx % 30 == 0:
            session.commit()
            set_tenant_context(session, org_id)

    # Demonstrate policy supersession on first legacy memory
    if len(created_events) >= 2 and created_events[0].supersession_status == "active":
        supersede_memory_event(
            session,
            org_id=org_id,
            event_id=created_events[0].id,
            actor_user_id=admin_user_id,
            reason="Superseded legacy Q1 tolerance under POL-2026-Q3-DEMO [DEMO].",
            replacement_decision="require_contract_addendum_and_grn",
        )

    session.commit()
    set_tenant_context(session, org_id)

    live_cycle = "skipped"
    if with_external_ai and hs.is_configured and exceptions:
        gq = GroqAdapter(settings)
        if gq.is_configured:
            sample_exc = exceptions[0]
            prop = generate_case_proposal(
                session=session,
                case_id=sample_exc.id,
                memory_mode="on",
                expected_version=None,
                bank_id=bank_id,
                hindsight=hs,
                groq=gq,
                org_id=org_id,
                reviewer_id="REV-DEMO",
                persist=True,
            )
            live_cycle = f"completed:{prop.id}:{prop.final_action}"
    hs.close()
    session.commit()
    set_tenant_context(session, org_id)
    return {
        "memory_events": len(created_events),
        "hindsight_retained": retained_live,
        "live_cycle": live_cycle,
    }


def run_held_out_demo_evaluation(
    session: Session,
    *,
    settings: Settings,
    org_id: str,
    max_cases: int = 60,
) -> dict[str, object]:
    """Run optional fair held-out evaluation (up to 60 scenarios) in an isolated eval bank."""
    set_tenant_context(session, org_id)
    hs = HindsightAdapter(settings)
    gq = GroqAdapter(settings)
    if not (hs.is_configured and gq.is_configured):
        return {"status": "skipped_unconfigured"}
    run = run_fair_evaluation(
        session=session,
        settings=settings,
        hindsight=hs,
        groq=gq,
        org_id=org_id,
        seed=42,
        max_cases=max_cases,
    )
    hs.close()
    return {"run_id": run.id, "status": run.status, "metrics": run.metrics_json}
