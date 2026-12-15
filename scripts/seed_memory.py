"""Seed historical demo resolutions into Hindsight Cloud (requires .env credentials)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.database import engine, init_db
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import Decision, ExceptionCase, Vendor
from app.services.seed import seed_demo_data


def main() -> int:
    settings = get_settings()
    adapter = HindsightAdapter(settings)
    if not adapter.is_configured:
        print("ERROR: HINDSIGHT_BASE_URL and HINDSIGHT_API_KEY must be set in .env.")
        return 1

    init_db()
    with Session(engine) as session:
        seed_demo_data(session, seed=42)
        adapter.bootstrap_bank(settings.hindsight_demo_bank, name="LedgerLoop Demo Bank")
        hist_cases = session.exec(
            select(ExceptionCase).where(ExceptionCase.is_historical_seed)
        ).all()
        items = []
        for case in hist_cases:
            vendor = session.get(Vendor, case.vendor_id)
            decision = session.exec(
                select(Decision).where(Decision.case_id == case.id)
            ).first()
            if not vendor or not decision:
                continue
            items.append(
                {
                    "content": (
                        f"Verified AP Resolution | Case {case.id} | Vendor {vendor.name} ({vendor.id}) | "
                        f"Exception Type: {case.primary_type} | Policy: {decision.policy_version} | "
                        f"Human Decision: {decision.action} | Reason: {decision.reason}"
                    ),
                    "document_id": case.id,
                    "tags": [
                        f"vendor:{vendor.id}",
                        f"type:{case.primary_type}",
                        f"policy:{decision.policy_version}",
                    ],
                    "metadata": {
                        "case_id": case.id,
                        "vendor_id": vendor.id,
                        "exception_type": case.primary_type,
                        "decision_action": decision.action,
                        "policy_version": decision.policy_version,
                        "date": decision.created_at.date().isoformat(),
                        "verified_outcome": decision.verified_outcome or "confirmed_valid",
                    },
                }
            )
        res = adapter.retain_history_batch(
            bank_id=settings.hindsight_demo_bank,
            items=items,
            document_id="demo-historical-seed",
        )
        print(f"Retained {len(items)} historical resolutions: {res}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
