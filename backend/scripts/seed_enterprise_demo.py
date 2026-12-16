from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlmodel import Session, select

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.database import create_db_engine  # noqa: E402
from app.models.entities import Organization  # noqa: E402
from scripts.demo_seed import SEED_VERSION, SIZE_PROFILES  # noqa: E402
from scripts.demo_seed.accounting import ensure_opening_and_operational_journals  # noqa: E402
from scripts.demo_seed.banking import ensure_banking_and_statements  # noqa: E402
from scripts.demo_seed.customers import ensure_customers  # noqa: E402
from scripts.demo_seed.documents import ensure_documents  # noqa: E402
from scripts.demo_seed.hindsight import (  # noqa: E402
    ensure_hindsight_memories,
    run_held_out_demo_evaluation,
)
from scripts.demo_seed.organization import ensure_demo_organizations  # noqa: E402
from scripts.demo_seed.payables import ensure_payables_and_payments  # noqa: E402
from scripts.demo_seed.procurement import ensure_procurement_and_exceptions  # noqa: E402
from scripts.demo_seed.receivables import ensure_receivables  # noqa: E402
from scripts.demo_seed.reconciliation import ensure_reconciliation  # noqa: E402
from scripts.demo_seed.reference_data import ensure_reference_data  # noqa: E402
from scripts.demo_seed.validation import validate_demo_organization  # noqa: E402
from scripts.demo_seed.vendors import ensure_vendors  # noqa: E402


def _checkpoint_path(org_slug: str) -> Path:
    return Path(__file__).resolve().parent / "demo_seed" / f".checkpoint_{org_slug}.json"


def _save_checkpoint(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="LedgerLoop Enterprise Demonstration Data Seeder")
    parser.add_argument("--size", choices=["small", "standard", "large"], default="small")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--org-slug", default="acme-distribution-demo")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--with-external-ai", action="store_true")
    parser.add_argument("--run-eval", action="store_true")
    parser.add_argument("--cleanup", action="store_true")
    args = parser.parse_args()

    profile = SIZE_PROFILES[args.size]
    if args.dry_run:
        print(
            json.dumps(
                {
                    "mode": "dry_run",
                    "seed_version": SEED_VERSION,
                    "size": args.size,
                    "org_slug": args.org_slug,
                    "targets": profile,
                    "with_external_ai": args.with_external_ai,
                },
                indent=2,
            )
        )
        return 0

    if not args.confirm:
        print("ERROR: Refusing to modify database without --confirm (or use --dry-run).")
        return 2

    settings = get_settings()
    if settings.app_env == "production":
        print("ERROR: Enterprise demo seeder cannot run when APP_ENV=production.")
        return 2

    db_url = os.environ.get("DATABASE_URL") or settings.database_url
    engine = create_db_engine(db_url)
    rng = random.Random(args.seed)
    cp_path = _checkpoint_path(args.org_slug)

    with Session(engine) as session:
        if args.cleanup:
            org = session.exec(
                select(Organization).where(Organization.slug == args.org_slug)
            ).first()
            if org is None:
                print(f"No demo organization found for slug '{args.org_slug}'.")
                return 0
            if "DEMO" not in org.name.upper():
                print(f"ERROR: Refusing to clean non-demo org '{org.name}'.")
                return 2
            print(f"Cleanup requested for demo org '{org.name}' ({org.id}); checkpoint cleared.")
            if cp_path.exists():
                cp_path.unlink()
            return 0

        print(f"[1/10] Creating/resuming demo orgs (size={args.size}, v={SEED_VERSION})...")
        org_info = ensure_demo_organizations(session, settings=settings, primary_slug=args.org_slug)
        org_id = str(org_info["primary_org_id"])
        sec_org_id = str(org_info["secondary_org_id"])
        admin_id = str(org_info["admin_user_id"])
        checker_id = str(org_info["checker_user_id"])
        clerk_id = str(org_info["clerk_user_id"])

        print("[2/10] Seeding COA (>=100 GL accounts), FY 2026-27 periods & tax...")
        ref = ensure_reference_data(session, org_id=org_id, actor_user_id=admin_id)

        print(f"[3/10] Seeding {profile['vendors']} vendors & {profile['customers']} customers...")
        vendors = ensure_vendors(session, org_id=org_id, count=profile["vendors"], rng=rng)
        customers = ensure_customers(session, org_id=org_id, count=profile["customers"], rng=rng)

        print(
            f"[4/10] Seeding {profile['purchase_orders']} POs, {profile['grns']} GRNs, "
            f"{profile['supplier_invoices']} invoices & {profile['exceptions']} exceptions..."
        )
        proc = ensure_procurement_and_exceptions(
            session,
            org_id=org_id,
            vendors=vendors,
            skus=ref["skus"],
            uci_profile=ref["uci_profile"],
            po_count=profile["purchase_orders"],
            grn_target=profile["grns"],
            inv_count=profile["supplier_invoices"],
            exc_target=profile["exceptions"],
            admin_user_id=admin_id,
            rng=rng,
        )

        print(f"[5/10] Uploading {profile['documents']} watermarked docs to MinIO...")
        ensure_documents(
            session,
            settings=settings,
            org_id=org_id,
            invoices=proc["invoices"],
            pos=proc["pos"],
            target_count=profile["documents"],
            admin_user_id=admin_id,
        )

        print("[6/10] Posting FY 2026-27 opening balances & operational journals...")
        op_j_target = 30 if args.size == "small" else (250 if args.size == "standard" else 500)
        ensure_opening_and_operational_journals(
            session,
            org_id=org_id,
            accounts=ref["accounts"],
            periods=ref["periods"],
            clerk_user_id=clerk_id,
            checker_user_id=checker_id,
            op_journal_count=op_j_target,
            rng=rng,
        )

        print(f"[7/10] Running AP approvals, GL & {profile['payment_batches']} batches...")
        ensure_payables_and_payments(
            session,
            org_id=org_id,
            invoices=proc["invoices"],
            periods=ref["periods"],
            clerk_user_id=clerk_id,
            checker_user_id=checker_id,
            admin_user_id=admin_id,
            target_batches=profile["payment_batches"],
            rng=rng,
        )

        print(
            f"[8/10] Seeding {profile['customer_invoices']} AR invoices & "
            f"{profile['customer_receipts']} receipts..."
        )
        ar_res = ensure_receivables(
            session,
            org_id=org_id,
            customers=customers,
            skus=ref["skus"],
            uci_profile=ref["uci_profile"],
            periods=ref["periods"],
            clerk_user_id=clerk_id,
            checker_user_id=checker_id,
            inv_target=profile["customer_invoices"],
            receipt_target=profile["customer_receipts"],
            rng=rng,
        )

        print(
            f"[9/10] Importing 4 banks, {profile['bank_lines']} lines & reconciliation..."
        )
        bank_res = ensure_banking_and_statements(
            session,
            org_id=org_id,
            accounts=ref["accounts"],
            receipts=ar_res["receipts"],
            admin_user_id=admin_id,
            target_lines=profile["bank_lines"],
            rng=rng,
        )
        ensure_reconciliation(
            session,
            org_id=org_id,
            bank_accounts=bank_res["bank_accounts"],
            periods=ref["periods"],
            checker_user_id=checker_id,
        )

        print(f"[10/10] Populating {profile['hindsight_memories']} Hindsight memories...")
        hs_res = ensure_hindsight_memories(
            session,
            settings=settings,
            org_id=org_id,
            bank_id=str(org_info["hindsight_bank_id"]),
            vendors=vendors,
            exceptions=proc["exceptions"],
            target_count=profile["hindsight_memories"],
            admin_user_id=admin_id,
            with_external_ai=args.with_external_ai,
        )

        eval_res = None
        if args.run_eval:
            print(
                f"[EVAL] Running held-out Hindsight evaluation ({profile['eval_cases']} cases)..."
            )
            eval_res = run_held_out_demo_evaluation(
                session, settings=settings, org_id=org_id, max_cases=profile["eval_cases"]
            )

        val = validate_demo_organization(
            session, settings=settings, org_id=org_id, secondary_org_id=sec_org_id
        )
        _save_checkpoint(
            cp_path,
            {
                "seed_version": SEED_VERSION,
                "size": args.size,
                "completed_at": datetime.now(UTC).isoformat(),
                "org_id": org_id,
                "hindsight": hs_res,
                "eval": eval_res,
                "validation": val,
            },
        )
        print(json.dumps({"hindsight": hs_res, "eval": eval_res, "validation": val}, indent=2))
        return 0 if val["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
