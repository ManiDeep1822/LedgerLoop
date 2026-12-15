"""Live Phase 10 validation for Tasks 2, 3, 4, 5 (6-case pilot), and 6 using isolated DB/banks."""
import json
import os
import sys
import tempfile
import time
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlmodel import Session, SQLModel, create_engine

from app.core.config import get_settings
from app.integrations.groq_client import GroqAdapter
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import Decision, ExceptionCase, MemoryOperation
from app.services.benchmark import run_fair_evaluation
from app.services.decisions import record_human_decision
from app.services.memory import process_single_operation
from app.services.resolver import generate_case_proposal
from app.services.seed import seed_demo_data


def main() -> int:
    settings = get_settings()
    hindsight = HindsightAdapter(settings)
    groq = GroqAdapter(settings)

    if not hindsight.is_configured or not groq.is_configured:
        print("ERROR: Missing Hindsight or Groq credentials in .env")
        return 1

    results: dict = {}

    # --- TASK 2: Live Hindsight Verification ---
    bank_a = f"ledgerloop-inttest-{uuid.uuid4().hex[:6]}"
    bank_empty = f"ledgerloop-empty-{uuid.uuid4().hex[:6]}"
    t0 = time.perf_counter()
    ok_a = hindsight.bootstrap_bank(bank_a, name="LedgerLoop Phase 10 IntTest")
    ok_empty = hindsight.bootstrap_bank(bank_empty, name="LedgerLoop Empty Isolation")
    ret1 = hindsight.retain_resolution(
        bank_id=bank_a,
        document_id="INT-CASE-001",
        content="Verified AP Resolution | Case INT-CASE-001 | Vendor VND-001 (Sri Sai Traders) | Type rate_variance | Action recommend_approve | Reason: Approved 1.8% rounding tolerance per agreement.",
        tags=["vendor:VND-001", "type:rate_variance", "policy:POL-2026-Q4"],
        metadata={
            "case_id": "INT-CASE-001",
            "vendor_id": "VND-001",
            "exception_type": "rate_variance",
            "decision_action": "recommend_approve",
            "policy_version": "POL-2026-Q4",
            "date": "2026-12-16",
            "verified_outcome": "confirmed_valid",
        },
        retain_async=False,
    )
    # Update same document_id (deduplication / upsert check)
    ret_upd = hindsight.retain_resolution(
        bank_id=bank_a,
        document_id="INT-CASE-001",
        content="Verified AP Resolution (Updated) | Case INT-CASE-001 | Vendor VND-001 (Sri Sai Traders) | Type rate_variance | Action recommend_approve | Reason: Updated 1.8% rounding tolerance verified.",
        tags=["vendor:VND-001", "type:rate_variance", "policy:POL-2026-Q4"],
        metadata={
            "case_id": "INT-CASE-001",
            "vendor_id": "VND-001",
            "exception_type": "rate_variance",
            "decision_action": "recommend_approve",
            "policy_version": "POL-2026-Q4",
            "date": "2026-12-16",
            "verified_outcome": "confirmed_valid",
        },
        retain_async=False,
    )
    rec_a = hindsight.recall_for_exception(
        bank_id=bank_a,
        query="Sri Sai Traders rate variance",
        vendor_id="VND-001",
        exception_type="rate_variance",
        current_policy_version="POL-2026-Q4",
    )
    rec_other_vendor = hindsight.recall_for_exception(
        bank_id=bank_a,
        query="Deccan Packaging rate variance",
        vendor_id="VND-002",
        exception_type="rate_variance",
        current_policy_version="POL-2026-Q4",
    )
    rec_empty = hindsight.recall_for_exception(
        bank_id=bank_empty,
        query="Sri Sai Traders rate variance",
        vendor_id="VND-001",
        exception_type="rate_variance",
        current_policy_version="POL-2026-Q4",
    )
    refl = hindsight.reflect_why(
        bank_id=bank_a,
        query="Why are Sri Sai Traders rate variances approved?",
        tags=["vendor:VND-001"],
    )
    results["task2_hindsight"] = {
        "bank_a": bank_a,
        "bootstrap_ok": ok_a and ok_empty,
        "retain_status": ret1.status,
        "update_status": ret_upd.status,
        "recall_count": len(rec_a.items),
        "recall_latency_ms": rec_a.latency_ms,
        "recalled_ids": [i.memory_id for i in rec_a.items],
        "recalled_source_cases": [i.source_case_id for i in rec_a.items],
        "other_vendor_applicable_count": sum(1 for i in rec_other_vendor.items if i.applicable),
        "empty_bank_recall_count": len(rec_empty.items),
        "reflect_degraded": refl.get("degraded"),
        "reflect_answer_preview": str(refl.get("answer") or "")[:160],
        "total_ms": int((time.perf_counter() - t0) * 1000),
    }

    # --- Temp isolated SQLite DB for Tasks 3, 4, 5, 6 ---
    tmp_db = os.path.join(tempfile.gettempdir(), f"ledgerloop_p10_{uuid.uuid4().hex[:6]}.db")
    engine = create_engine(f"sqlite:///{tmp_db}")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        seed_demo_data(session, seed=42)

        # --- TASK 4: End-to-End Learning Loop + Restart Persistence ---
        loop_bank = f"ledgerloop-loop-{uuid.uuid4().hex[:6]}"
        hindsight.bootstrap_bank(loop_bank, name="LedgerLoop Learning Loop")

        # 1. Baseline proposal on EXC-201 (no precedent in loop_bank)
        base_prop = generate_case_proposal(
            session=session,
            case_id="EXC-201",
            memory_mode="on",
            expected_version=1,
            bank_id=loop_bank,
            hindsight=hindsight,
            groq=groq,
        )
        # 2. Human correction recorded
        dec, op, _ = record_human_decision(
            session=session,
            case_id="EXC-201",
            proposal_id=base_prop.id,
            action="hold",
            reason="Vendor VND-001 agreed to hold 1.8% rate variances pending quarterly credit note.",
            expected_version=1,
            idempotency_key=f"p10-loop-{uuid.uuid4().hex[:6]}",
            bank_id=loop_bank,
            hindsight=hindsight,
        )
        # Poll outbox until synchronized (bounded 30s)
        for _ in range(15):
            if op.status == "synchronized":
                break
            time.sleep(2)
            op = process_single_operation(session, hindsight, op)
        # 3. Simulate backend restart with fresh HindsightAdapter
        hindsight.close()
        fresh_hindsight = HindsightAdapter(settings)

        # 4. Open a different VND-001 case (EXC-213 is VND-001 in seed)
        followup_prop = generate_case_proposal(
            session=session,
            case_id="EXC-213",
            memory_mode="on",
            expected_version=1,
            bank_id=loop_bank,
            hindsight=fresh_hindsight,
            groq=groq,
        )
        results["task4_learning_loop"] = {
            "loop_bank": loop_bank,
            "baseline_action": base_prop.final_action,
            "baseline_evidence_count": len(base_prop.retrieved_evidence_json or []),
            "decision_id": dec.id,
            "outbox_status": op.status,
            "followup_case": "EXC-213",
            "followup_action": followup_prop.final_action,
            "followup_evidence_count": len(followup_prop.retrieved_evidence_json or []),
            "followup_cited_ids": followup_prop.cited_memory_ids_json,
            "followup_rationale": followup_prop.rationale,
        }
        fresh_hindsight.close()

        # --- TASK 6: Adversarial Finance Cases ---
        adv_unreg = generate_case_proposal(
            session=session,
            case_id="EXC-204",  # Unregistered vendor
            memory_mode="on",
            expected_version=1,
            bank_id=bank_a,
            hindsight=HindsightAdapter(settings),
            groq=groq,
        )
        adv_dup = generate_case_proposal(
            session=session,
            case_id="EXC-203",  # Possible duplicate
            memory_mode="on",
            expected_version=1,
            bank_id=bank_a,
            hindsight=HindsightAdapter(settings),
            groq=groq,
        )
        adv_grn = generate_case_proposal(
            session=session,
            case_id="EXC-208",  # Missing GRN
            memory_mode="on",
            expected_version=1,
            bank_id=bank_a,
            hindsight=HindsightAdapter(settings),
            groq=groq,
        )
        results["task6_adversarial"] = {
            "unregistered_vendor_EXC204": {
                "final_action": adv_unreg.final_action,
                "safety_flags": adv_unreg.safety_flags_json,
            },
            "possible_duplicate_EXC203": {
                "final_action": adv_dup.final_action,
                "safety_flags": adv_dup.safety_flags_json,
            },
            "missing_grn_EXC208": {
                "final_action": adv_grn.final_action,
                "safety_flags": adv_grn.safety_flags_json,
            },
        }

        # --- TASK 5: 18-Case Live Benchmark (after 6-case pilot) ---
        pilot_hindsight = HindsightAdapter(settings)
        pilot_run = run_fair_evaluation(
            session=session,
            settings=settings,
            hindsight=pilot_hindsight,
            groq=groq,
            seed=42,
            max_cases=18,
        )
        pilot_hindsight.close()
        results["task5_benchmark_18_cases"] = {
            "run_id": pilot_run.id,
            "bank_id": pilot_run.bank_id,
            "status": pilot_run.status,
            "metrics": pilot_run.metrics_json,
        }

    print(json.dumps(results, indent=2))
    try:
        os.remove(tmp_db)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
