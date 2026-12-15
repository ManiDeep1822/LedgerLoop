"""Opt-in live smoke test for Hindsight Cloud and Groq API."""
import os
import sys
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.integrations.groq_client import GroqAdapter
from app.integrations.hindsight import HindsightAdapter


def main() -> int:
    settings = get_settings()
    hindsight = HindsightAdapter(settings)
    groq = GroqAdapter(settings)

    if not hindsight.is_configured:
        print("SKIP: HINDSIGHT_BASE_URL / HINDSIGHT_API_KEY not configured.")
    else:
        bank_id = f"ledgerloop-smoke-{uuid.uuid4().hex[:6]}"
        print(f"Bootstrapping isolated smoke bank: {bank_id}")
        ok = hindsight.bootstrap_bank(bank_id, name="LedgerLoop Smoke")
        print(f"bootstrap_bank: {ok}")
        res = hindsight.retain_resolution(
            bank_id=bank_id,
            document_id="SMOKE-001",
            content="Verified AP Resolution | Vendor VND-001 | Rate variance 1.8% approved.",
            tags=["vendor:VND-001", "type:rate_variance"],
            metadata={
                "case_id": "SMOKE-001",
                "vendor_id": "VND-001",
                "exception_type": "rate_variance",
                "decision_action": "recommend_approve",
                "policy_version": "POL-2026-Q4",
                "date": "2026-12-15",
            },
            retain_async=False,
        )
        print(f"retain_resolution: {res}")
        rec = hindsight.recall_for_exception(
            bank_id=bank_id,
            query="Sri Sai Traders rate variance",
            vendor_id="VND-001",
            exception_type="rate_variance",
            current_policy_version="POL-2026-Q4",
        )
        print(f"recall_for_exception: items={len(rec.items)}, degraded={rec.degraded}, ms={rec.latency_ms}")

    if not groq.is_configured:
        print("SKIP: GROQ_API_KEY not configured.")
    else:
        g_res = groq.propose(
            user_prompt="Invoice has 1.8% rate variance on PO-100. Recommend action."
        )
        print(f"groq.propose: model={g_res.model}, error={g_res.error}, rec={g_res.recommendation}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
