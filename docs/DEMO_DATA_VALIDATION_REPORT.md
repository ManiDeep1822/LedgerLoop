# Demo Data Validation Report (Financial Realism Audit)

**Organization:** `org-demo-acme-fy2627` (`Acme Distribution Pvt. Ltd. — DEMO`)  
**Validation Timestamp:** `2026-12-16T07:34:06.851288+00:00`

## 1. Accounting & Subledger Invariants
| Check | Result | Measured Evidence |
| :--- | :---: | :--- |
| **Posted Journals Balanced** | **PASS** | `4,879` posted journals, `0` unbalanced |
| **Balance Sheet Equation (`A = L + E`)** | **PASS** | `equation_balanced = true` (`4,257,449,821 == 1,678,768,930 + 2,578,680,891` paise, diff `0`) |
| **Cash Flow GL Reconciliation** | **PASS** | `reconciles_with_gl = true` (Closing Cash `2,014,136,103` paise = `+₹2.01 Cr`) |
| **AP Subledger vs GL (`2100`)** | **PASS** | `134,309,060 == 134,309,060` paise (Variance: **0**) |
| **AR Subledger vs GL (`1200`)** | **PASS** | `536,661,409 == 536,661,409` paise (Variance: **0**) |
| **MinIO Object Storage Parity** | **PASS** | `minio_sample_verified = true` |
| **PostgreSQL RLS Cross-Tenant Isolation** | **PASS** | `0` leaked rows under `org-demo-horizon-pkg` |

## 2. Live Hindsight Retention & Recall Evidence
- **Bank:** `ledgerloop-demo-6411ea-2026`
- **Live Recall Verification:** `recall_for_exception` returned **18** live memories from Hindsight Cloud, including:
  - `a312974d-2dbe-4de2-b4c5-fd8eb880618a` (`demo-mem-org-demo-acme-fy2627-0001`)
  - `88d2fb4f-203d-4c81-8c0f-6f69211fd849` (`mev-ap_exception-EXC-2627-0013-08246d`)
  - `3fae687c-49a1-49c6-8964-f378999188c5` (`mev-ap_exception-EXC-2627-0001-01ccaa`)
- **Live Proposal Generated:** `PROP-2C84F88579` (`request_information`).

## 3. Regression & E2E Suites
- **Backend Linter (`uv run ruff check`):** 0 errors across `app/`, `tests/`, `scripts/demo_seed/`, `scripts/seed_enterprise_demo.py`.
- **Backend Regression (`uv run pytest`):** **31 passed, 0 failed** (13.35s).
- **Playwright E2E (`npx playwright test`):** **6 passed, 0 failed** (32.0s) against live Docker stack (`http://127.0.0.1:5173`).
