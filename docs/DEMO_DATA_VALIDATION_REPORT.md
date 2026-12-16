# Demo Data Validation Report

**Organization:** `org-demo-acme-distribution-` (`Acme Distribution Pvt. Ltd. — DEMO`)  
**Validation Timestamp:** `2026-12-16T07:18:00.993057+00:00`

## 1. Accounting & Subledger Invariants
| Check | Result | Measured Evidence |
| :--- | :---: | :--- |
| **Posted Journals Balanced** | **PASS** | `4,281` posted journals, `0` unbalanced |
| **Balance Sheet Equation (`A = L + E`)** | **PASS** | `equation_balanced = true` (`-6,554,006,419 == 3,449,470,278 + -10,003,476,697` paise) |
| **Cash Flow GL Reconciliation** | **PASS** | `reconciles_with_gl = true` |
| **AP Subledger vs GL (`2100`)** | **PASS** | `2,500,919,714 == 2,500,919,714` paise (Variance: **0**) |
| **AR Subledger vs GL (`1200`)** | **PASS** | `356,236,333 == 356,236,333` paise (Variance: **0**) |
| **MinIO Object Storage Parity** | **PASS** | Sample document byte length & key verified (`minio_sample_verified = true`) |
| **PostgreSQL RLS Cross-Tenant Isolation** | **PASS** | `0` leaked rows from `org-demo-acme-distribution-` under `org-demo-horizon-pkg` context |

## 2. Regression, Linter & Restart Persistence
- **Backend Linter (`uv run ruff check .`):** 0 errors.
- **Playwright E2E (`npx playwright test`):** **6 passed, 0 failed** (30.5s) against live Docker frontend (`http://127.0.0.1:5173`).
- **Frontend Lint & Build (`npm run lint && npm run build`):** 0 errors.
- **Docker Restart Persistence:** Restarted `backend` and `frontend` containers and confirmed `4,281` journals persisted cleanly in PostgreSQL.
