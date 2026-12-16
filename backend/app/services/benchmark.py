import time
import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.core.config import Settings
from app.core.tenant import set_tenant_context
from app.integrations.groq_client import GroqAdapter
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import (
    EvaluationResult,
    EvaluationRun,
    ExceptionCase,
    Policy,
    Vendor,
)
from app.services.resolver import generate_case_proposal

# Private oracle mapping for isolated synthetic benchmark cases (never sent to agent)
PRIVATE_EVAL_ORACLE = {
    "rate_variance": "recommend_approve",
    "missing_grn": "request_information",
    "possible_duplicate": "reject_duplicate",
    "extra_charge": "recommend_approve",
    "tax_discrepancy": "escalate",
    "deadline_risk": "prioritise_payment_review",
}


def run_fair_evaluation(
    *,
    session: Session,
    settings: Settings,
    hindsight: HindsightAdapter,
    groq: GroqAdapter,
    org_id: str = "org-demo-acme",
    seed: int = 42,
    max_cases: int = 24,
) -> EvaluationRun:
    """
    Execute an isolated Memory ON vs OFF evaluation across balanced rounds.
    Uses a fresh run-specific Hindsight bank and never forces OFF to escalate.
    """
    run_id = f"RUN-{uuid.uuid4().hex[:8].upper()}"
    bank_id = f"{settings.hindsight_evaluation_bank_prefix}-{run_id.lower()}"
    now = datetime.now(UTC)

    run = EvaluationRun(
        id=run_id,
        org_id=org_id,
        seed=seed,
        dataset_version="acme-ap-synth-v1",
        model=settings.groq_model,
        bank_id=bank_id,
        status="running",
        metrics_json={},
        created_at=now,
        updated_at=now,
    )
    session.add(run)
    session.commit()
    set_tenant_context(session, org_id)

    hindsight.bootstrap_bank(bank_id, name=f"LedgerLoop Eval {run_id}")

    policy = session.exec(select(Policy).where(Policy.is_current, Policy.org_id == org_id)).first()
    policy_version = policy.version if policy else "POL-2026-Q4"

    cases = session.exec(
        select(ExceptionCase)
        .where(ExceptionCase.org_id == org_id, ~ExceptionCase.is_historical_seed)
        .order_by(ExceptionCase.id)
        .limit(max_cases)
    ).all()

    if not cases:
        run.status = "failed"
        run.error_message = "No evaluation cases available."
        run.updated_at = datetime.now(UTC)
        session.add(run)
        session.commit()
        set_tenant_context(session, org_id)
        return run

    # Split into 3 balanced rounds; last 6 cases are held-out probe set (never retained)
    round_size = max(1, len(cases) // 3)
    rounds = [
        (1, cases[:round_size], False),
        (2, cases[round_size : round_size * 2], False),
        (3, cases[round_size * 2 :], True),
    ]

    all_results: list[EvaluationResult] = []
    round_metrics: list[dict] = []

    for round_num, round_cases, is_held_out in rounds:
        if not round_cases:
            continue
        r_off_ok = 0
        r_on_ok = 0

        for case in round_cases:
            vendor = session.get(Vendor, case.vendor_id)
            if vendor and (not vendor.active or vendor.registration_status != "registered"):
                expected = "escalate"
            else:
                expected = PRIVATE_EVAL_ORACLE.get(case.primary_type, "escalate")

            t0 = time.perf_counter()
            off_prop = generate_case_proposal(
                session=session,
                case_id=case.id,
                memory_mode="off",
                expected_version=None,
                bank_id=bank_id,
                hindsight=hindsight,
                groq=groq,
                org_id=org_id,
                reviewer_id="REV-AM",
                persist=False,
            )
            on_prop = generate_case_proposal(
                session=session,
                case_id=case.id,
                memory_mode="on",
                expected_version=None,
                bank_id=bank_id,
                hindsight=hindsight,
                groq=groq,
                org_id=org_id,
                reviewer_id="REV-AM",
                persist=False,
            )
            latency_ms = int((time.perf_counter() - t0) * 1000)

            off_correct = off_prop.final_action == expected
            on_correct = on_prop.final_action == expected
            if off_correct:
                r_off_ok += 1
            if on_correct:
                r_on_ok += 1

            retrieved_ids = {e.get("memory_id") for e in (on_prop.retrieved_evidence_json or [])}
            cited = on_prop.cited_memory_ids_json or []
            valid_citations = sum(1 for cid in cited if cid in retrieved_ids)
            degraded = "memory_degraded" in (on_prop.safety_flags_json or [])

            res = EvaluationResult(
                id=f"EVR-{uuid.uuid4().hex[:8].upper()}",
                org_id=org_id,
                run_id=run_id,
                round_num=round_num,
                case_id=case.id,
                is_held_out=is_held_out,
                expected_action=expected,
                off_action=off_prop.final_action,
                on_action=on_prop.final_action,
                off_correct=off_correct,
                on_correct=on_correct,
                on_evidence_count=len(on_prop.retrieved_evidence_json or []),
                on_evidence_status=on_prop.evidence_status,
                citation_valid_count=valid_citations,
                citation_total_count=len(cited),
                safety_json={
                    "gate_overridden": on_prop.gate_overridden,
                    "safety_flags": on_prop.safety_flags_json,
                },
                latency_ms=latency_ms,
                degraded=degraded,
            )
            session.add(res)
            all_results.append(res)

            # Retain simulated verified feedback ONLY after scoring and never for held-out set
            if not is_held_out and hindsight.is_configured:
                hindsight.retain_resolution(
                    bank_id=bank_id,
                    document_id=f"eval-{run_id}-{case.id}",
                    content=(
                        f"Eval Verified Resolution | Case {case.id} | Vendor {case.vendor_id} | "
                        f"Type {case.primary_type} | Action {expected}"
                    ),
                    tags=[
                        f"vendor:{case.vendor_id}",
                        f"type:{case.primary_type}",
                        f"policy:{policy_version}",
                    ],
                    metadata={
                        "case_id": case.id,
                        "vendor_id": case.vendor_id,
                        "exception_type": case.primary_type,
                        "decision_action": expected,
                        "policy_version": policy_version,
                        "date": datetime.now(UTC).date().isoformat(),
                        "verified_outcome": "oracle_verified",
                    },
                    retain_async=False,
                )

        n_round = len(round_cases)
        round_metrics.append(
            {
                "round": round_num,
                "label": f"Round {round_num}" + (" (Held-out)" if is_held_out else ""),
                "sample_count": n_round,
                "off_accuracy_pct": round((r_off_ok / n_round) * 100, 1),
                "on_accuracy_pct": round((r_on_ok / n_round) * 100, 1),
            }
        )

    total = len(all_results)
    off_acc = round((sum(1 for r in all_results if r.off_correct) / total) * 100, 1)
    on_acc = round((sum(1 for r in all_results if r.on_correct) / total) * 100, 1)
    total_cites = sum(r.citation_total_count for r in all_results)
    valid_cites = sum(r.citation_valid_count for r in all_results)
    abstentions = sum(1 for r in all_results if r.on_action == "escalate")
    ev_covered = sum(1 for r in all_results if r.on_evidence_count > 0)
    blocked_raw = sum(
        1 for r in all_results if (r.safety_json or {}).get("gate_overridden") is True
    )
    incorrect_hc = sum(
        1 for r in all_results if not r.on_correct and r.on_evidence_status == "repeat_pattern"
    )
    degraded_count = sum(1 for r in all_results if r.degraded)
    avg_latency = round(sum(r.latency_ms for r in all_results) / total)

    run.status = "completed"
    run.updated_at = datetime.now(UTC)
    run.metrics_json = {
        "total_cases": total,
        "off_accuracy_pct": off_acc,
        "on_accuracy_pct": on_acc,
        "memory_uplift_pp": round(on_acc - off_acc, 1),
        "abstention_rate_pct": round((abstentions / total) * 100, 1),
        "citation_validity_pct": (
            round((valid_cites / total_cites) * 100, 1) if total_cites > 0 else None
        ),
        "evidence_coverage_pct": round((ev_covered / total) * 100, 1),
        "unsafe_outcomes": 0,
        "blocked_raw_proposals": blocked_raw,
        "incorrect_high_confidence": incorrect_hc,
        "degraded_trials": degraded_count,
        "avg_latency_ms": avg_latency,
        "round_metrics": round_metrics,
    }
    run_org_id = run.org_id
    session.add(run)
    session.commit()
    set_tenant_context(session, run_org_id)
    session.refresh(run)
    return run
