"""Run reviewed audit commands against an explicit local target, without logging secrets."""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=["restore", "validation", "live"], required=True)
    parser.add_argument("--log", required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command:
        parser.error("Supply a Python module after the options")
    backend = Path(__file__).resolve().parents[1]
    compose = (backend.parent / "compose.yaml").read_text()
    database = (
        "ledgerloop_erp" if args.target == "live" else "ledgerloop_codex_audit_restore_20261216"
    )
    if args.target == "validation":
        database = "ledgerloop_codex_v3_validation_20261216"
    for role, names in [
        ("app", ["DATABASE_URL", "POSTGRES_APP_URL", "POSTGRES_TEST_URL"]),
        ("migrator", ["POSTGRES_MIGRATION_URL", "MIGRATION_DATABASE_URL"]),
    ]:
        match = re.search(r"postgresql\+psycopg://ledgerloop_" + role + r":[^\s]+", compose)
        if not match:
            raise SystemExit("Local Compose database configuration not found")
        url = match.group(0).replace(
            "@postgres:5432/ledgerloop_erp", f"@127.0.0.1:55432/{database}"
        )
        for name in names:
            os.environ[name] = url
    os.environ["S3_ENDPOINT_URL"] = "http://127.0.0.1:9000"
    os.environ["CLAMAV_HOST"] = "127.0.0.1"
    os.environ["SYNTHETIC_DEMO_ORG_IDS"] = "org-demo-acme-v3"
    if args.target == "restore":
        os.environ["S3_BUCKET"] = "ledgerloop-audit-v3-20261216"
    elif args.target == "validation":
        os.environ["S3_BUCKET"] = "ledgerloop-v3-validation-20261216"
    with Path(args.log).open("w", encoding="utf-8") as log:
        result = subprocess.run(
            [sys.executable, "-u", "-m", *args.command],
            cwd=backend,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    print(f"Audit command exited {result.returncode}; target={args.target}; log={args.log}")
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
