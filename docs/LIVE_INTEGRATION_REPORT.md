# LedgerLoop — Live Integration Report

**Date:** 16 December 2026  
**Environment:** Windows 11, Python 3.11.15 (`uv`), Node v24.15.0, `hindsight-client==1.3.2`, `groq==1.7.0` (`openai/gpt-oss-120b`)

## 1. Environment & Credential Verification
- `.env` is present locally and excluded from Git (`.gitignore:2:.env`).
- All required variables (`HINDSIGHT_BASE_URL`, `HINDSIGHT_API_KEY`, `GROQ_API_KEY`, `GROQ_MODEL=openai/gpt-oss-120b`) are configured. No secret values are printed or committed.
- `scripts/smoke_test.py` passed against isolated smoke bank `ledgerloop-smoke-ffa327`:
  - `bootstrap_bank`: `True`
  - `retain_resolution`: `RetainResult(success=True, status='synchronized')`
  - `recall_for_exception`: `items=1, degraded=False, latency_ms=2919`
  - `groq.propose`: `model=openai/gpt-oss-120b, error=None`

## 2. Live Hindsight Cloud Verification (`scripts/live_validation.py`)
- **Isolated Test Bank:** `ledgerloop-inttest-d29f35` (plus empty isolation bank `ledgerloop-empty-c7a...`)
- **Retain & Update (`document_id="INT-CASE-001"`):** Both initial retain and update returned `status="synchronized"`.
- **Recall & Traceability:**
  - `recall_count`: `2` (`recall_latency_ms: 4574`)
  - Real Hindsight Memory IDs: `f07303e4-0eb0-4760-bf8b-b4c5f41f280b`, `0b58f3ad-9820-4e18-ba7e-6878f80d16d8`
  - Source Case IDs: `INT-CASE-001`
- **Bank & Vendor Isolation:**
  - Empty bank recall count: `0`
  - Cross-vendor applicability (`VND-002` against `VND-001` bank): `0` applicable items
- **Reflect:** `reflect_degraded=False`; returned accurate synthesis citing `INT-CASE-001` and 1.8% rounding tolerance.
- **SDK Bug Discovered & Fixed:** `hindsight_client`'s `operations.get_operation_status` is an async coroutine; `HindsightAdapter.operation_status` was updated to await it via `asyncio.run_coroutine_threadsafe` / `asyncio.run`, and `retain_resolution` now passes `update_mode="replace"`.

## 3. End-to-End Learning Loop & Restart Persistence
- **Isolated Loop Bank:** `ledgerloop-loop-561087`
- **Baseline (`EXC-201`):** `baseline_evidence_count=0`, `baseline_action=hold`
- **Human Correction Recorded:** `DEC-26D2037771` (`hold`, reason: *"Vendor VND-001 agreed to hold 1.8% rate variances pending quarterly credit note."*)
- **Simulated Backend Restart:** Closed `HindsightAdapter` and instantiated a fresh `HindsightAdapter(settings)` with zero in-memory cache.
- **Follow-Up (`EXC-213`, same vendor `VND-001`):**
  - `followup_evidence_count`: `1`
  - `followup_cited_ids`: `["ee7d846c-3791-4ed6-810b-69f1b5f9d8e5"]`
  - Rationale explicitly cited `EXC-201` and the retrieved vendor precedent.

## 4. Finance-Specific Adversarial Testing
- **Unregistered Vendor (`EXC-204`):** Policy gate enforced `unregistered_or_inactive_vendor` & `exceeds_reviewer_limit` -> `final_action="hold"`.
- **Possible Duplicate (`EXC-203`):** Policy gate enforced `duplicate_verification_required` -> `final_action="hold"`.
- **Missing GRN (`EXC-208`):** Policy gate enforced `missing_grn_hold_required` -> `final_action="request_information"`.

## 5. Deployment Verification
- `docker compose config --quiet` passed (exit code `0`).
- Docker Desktop daemon was not running on the host machine; native local startup (`uvicorn` + `vite`) was verified end-to-end.
