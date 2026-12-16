# LedgerLoop — Stabilization & Verification Report

**Branch:** `feat/enterprise-demo-data`  
**Preserved Stabilization Commit:** `a6c84d2` (followed by CI Ruff line-wrap `f7f29ea` and production fallback-key guard)  
**Target Demonstration Organization:** `org-demo-acme-fy2627` (*Acme Distribution Pvt. Ltd. — DEMO*)

---

## 1. Completed & Verified Stabilization Tasks

| Task | Status | Evidence |
| :--- | :--- | :--- |
| Demo Endpoints (`org-demo-acme-fy2627`) | **Completed** | `200 OK` on `/api/v1/dashboard?from_date=2026-04-01&to_date=2026-12-16`, `/api/v1/exceptions`, `/api/v1/exceptions/{id}`, `/api/v1/documents/{id}/content`, and `/api/v1/memory/events`. |
| Category-Scoped Hindsight Retrieval | **Completed** | `recall_for_exception` in `backend/app/integrations/hindsight.py` enforces `tags_match="all"` on `[f"vendor:{vendor_id}", f"type:{exception_type}"]`; `reconciliation.py` adds `type:bank_reconciliation`. |
| Dev Compose Key Pinning & Prod Guard | **Completed** | `compose.yaml` pins dev-only fallback keys (`dev-local-...`, `MDEyMz...`); `validate_production_settings` in `backend/app/core/config.py` explicitly rejects both fallback literals when `APP_ENV=production`. |
| Full Backend Regression Suite | **Completed** | `uv run pytest -v`: **71 passed, 0 failed, 0 skipped** (`175.47s`) against live PostgreSQL (`55432`), MinIO (`9000`), and Hindsight Cloud. |
| Financial Integrity Invariants (`org-demo-acme-fy2627`) | **Completed** | `run_integrity_checks`: `all_passed: true` across **4,879** posted journals (`posted_journals_balanced: true`, `balance_sheet_equation_balanced: true`, `cash_flow_gl_reconciled: true`, `AP == GL: 134,309,060` paise, `AR == GL: 536,661,409` paise). |
| GitHub Actions CI (`PR #5`) | **Completed** | `secret-scan`, `backend`, `frontend`, and `docker-build` all passed on push and PR #5. |

---

## 2. Hindsight Learning Demonstration — Verified End-to-End

Executed on `org-demo-acme-fy2627` (Hindsight bank `ledgerloop-demo-6411ea-2026`, vendor `VND-2627-0089`, exception type `missing_grn`):

1. **Case A Baseline (`EXC-2627-0003`)**: Generated initial proposal `PROP-0154AE4F46` (`request_information`).
2. **Human Correction (`DEC-28B341F5CC`)**: Recorded `request_information` (*"Missing GRN for VND-2627-0089; require signed warehouse delivery challan before AP posting."*).
3. **Hindsight Retention (`MOP-5A9AA47F70`)**: Polled `GET /api/v1/memory/operations/MOP-5A9AA47F70` → `status: "synchronized"`, `provider_operation_id: "cc64d275-b832-47b5-8314-d0288fa2ad20"`.
4. **Case B Memory OFF Baseline (`EXC-2627-0113`)**: Proposed `escalate`.
5. **Case B Memory ON (`EXC-2627-0113`, Proposal `PROP-3B81857E2C`)**:
   - **Model:** `openai/gpt-oss-120b` (`gate_overridden: false`)
   - **Recommended Action (`raw_action` / `final_action`):** `request_information` (improved from Memory OFF `escalate`)
   - **Evidence Status & Safety Flags:** `evidence_status: "conflicting_evidence"`, `safety_flags_json: ["superseded_precedent_excluded", "conflicting_precedent", "missing_grn_hold_required"]`
   - **Valid Supporting Citations (`cited_memory_ids_json`, 4/4 present in `retrieved_evidence_json`):**
     - `48514e8b-fec2-4718-ae96-0ce560978f6f` (`EXC-2627-0003`, `request_information`, `human_verified`)
     - `115f6856-e475-4419-b215-936c6a3476b2` (`EXC-2627-0003`, `request_information`, `human_verified`)
     - `febeea4e-ff83-4662-bf51-f3fae8034d3f` (`mev-ap_exception-EXC-2627-0020-cc46fd`, `escalate`)
     - `10061d55-419d-48af-b74d-bc6ba7ee31fd` (`mev-ap_exception-EXC-2627-0020-cc46fd`, `escalate`)
   - **Comparison:** With Memory OFF, `EXC-2627-0113` defaulted to `escalate`. With Memory ON, the agent retrieved the human-verified `EXC-2627-0003` precedent from Hindsight Cloud, excluded superseded `POL-2026-Q1-LEGACY` entries, cited `EXC-2627-0003` directly in its rationale, and recommended `request_information`.

---

## 3. Remaining Stabilization Tasks

None — all stabilization and live Hindsight learning verification tasks are complete.
