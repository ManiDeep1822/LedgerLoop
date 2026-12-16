# LedgerLoop

**Enterprise Financial ERP & Hindsight-Powered AP/AR Decision Platform**  
*Production ERP Branch (`feat/production-erp`, RC `v2.0.0-erp-rc2`) · Preserved Hackathon MVP (`main` @ `c161629`, tag `v1.0.0-hackathon`)*

LedgerLoop combines a **PostgreSQL 16 multi-tenant ERP** (Master Data, Document OCR/ClamAV Pipeline, Double-Entry Accounting, Versioned Indian GST/TDS, Procure-to-Pay, Accounts Receivable, Bank Reconciliation, Financial Statements) with **Hindsight Cloud** institutional memory and deterministic policy gates.

> See [FINAL_RELEASE_ACCEPTANCE_REPORT.md](docs/FINAL_RELEASE_ACCEPTANCE_REPORT.md), [ERP_H_IMPLEMENTATION_REPORT.md](docs/ERP_H_IMPLEMENTATION_REPORT.md), [PRODUCTION_DEPLOYMENT_GUIDE.md](docs/PRODUCTION_DEPLOYMENT_GUIDE.md), and [SECURITY_AUDIT_REPORT.md](docs/SECURITY_AUDIT_REPORT.md) for release acceptance and hardening details.

---

## Architecture & Hindsight Memory Lifecycle

```text
React + Vite SaaS Workspace (TypeScript)
        │  Typed REST (/api/v1)
        ▼
FastAPI Modular Monolith
  ├── Deterministic 3-Way Matcher (Invoice / PO / GRN)
  ├── SQLite (Source of truth: integer paise, policies, decisions, outbox, audit)
  ├── Hindsight Adapter (ON only: vendor + type recall; outbox retain + status poll)
  └── Groq Adapter (openai/gpt-oss-120b, strict json_schema) ──▶ Deterministic Policy Gate
```

### Verified Learning Sequence (`EXC-201 -> DEC-26D2037771 -> EXC-213`)
```text
EXC-201 (0 precedents) ──▶ Human Correction (DEC-26D2037771) + Outbox (pending)
        │
        ▼
Hindsight Retain (ledgerloop-loop-561087) ──▶ Backend Restart (fresh client)
        │
        ▼
EXC-213 (same vendor VND-001) ──▶ Hindsight Recall (ee7d846c-3791-4ed6-810b-69f1b5f9d8e5)
```

---

## Actual Application Screenshots

### Exception Queue (`1440x900`)
![LedgerLoop Exception Queue](docs/screenshots/exceptions-1440x900.png)

### Case Review (`1440x900` & `390px` Mobile)
![LedgerLoop Case Review](docs/screenshots/case-review-1440x900.png)

---

## Production ERP Progress (`feat/production-erp`, Phases ERP-A & ERP-B)

- **ERP-A (Auth, Multi-Tenancy, RBAC & PostgreSQL 16 RLS):** Argon2id, HttpOnly JWT + rotating refresh-token families with reuse detection, CSRF double-submit protection, TOTP MFA + recovery codes, 20 fail-closed PostgreSQL RLS tables, and per-tenant Hindsight Cloud bank isolation (`docs/ERP_A_IMPLEMENTATION_REPORT.md`).
- **ERP-B (Master Data & Document Ingestion):** Tenant-isolated Vendor Directory (encrypted/masked PAN & bank details + maker-checker bank change requests), Purchase Orders, concurrent-safe Goods Receipts (`SELECT ... FOR UPDATE`), Invoices, private S3/MinIO document storage (`cgr.dev/chainguard/minio`), ClamAV malware quarantine (`clamav/clamav:stable`), `pdfplumber` / Tesseract OCR / CSV extraction pipeline, and 3-pane Extraction Verification Workspace (`docs/ERP_B_IMPLEMENTATION_REPORT.md`, `docs/ERP_B_DATABASE_SCHEMA.md`, `docs/ERP_B_API_CONTRACTS.md`, `docs/DOCUMENT_PROCESSING_ARCHITECTURE.md`).

### Run ERP Stack via Docker Compose
```powershell
docker compose up -d --build
# Frontend: http://127.0.0.1:5173
# MinIO S3: http://127.0.0.1:9000 (Console: 9001)
# Postgres 16: 127.0.0.1:55432
```

---

## Fair Benchmark Results (`RUN-03BCFED9`, 18 Paired Cases)

- **Memory OFF Accuracy:** `16.7%` (`3/18`)
- **Memory ON Accuracy:** `38.9%` (`7/18`) — **+22.2 pp uplift**
- **Round 3 (Held-out, never retained):** OFF `16.7%` (`1/6`) vs. ON `66.7%` (`4/6`)
- **Citation Validity:** `100.0%` | **Unsafe Outcomes:** `0` | **Degraded Trials:** `0`

See [docs/BENCHMARK_CASE_STUDY.md](docs/BENCHMARK_CASE_STUDY.md) and [docs/LIVE_INTEGRATION_REPORT.md](docs/LIVE_INTEGRATION_REPORT.md) for full details.

---

## Quickstart (Windows PowerShell)

1. Copy `.env.example` to `.env` and populate `HINDSIGHT_BASE_URL`, `HINDSIGHT_API_KEY`, and `GROQ_API_KEY`.
2. (Optional) Seed historical demo resolutions into Hindsight Cloud:
   ```powershell
   cd backend
   uv run python ..\scripts\seed_memory.py
   ```
3. Start both services:
   ```powershell
   .\scripts\dev.ps1
   ```
4. Open `http://localhost:5173/exceptions`.

### Verification Commands

```powershell
# Backend
cd backend
uv sync --frozen
uv run ruff check .
uv run pytest

# Frontend
cd frontend
npm ci
npm run lint
npm test
npm run build
npx playwright test
```

---

## Docker Compose Deployment (Verified)

### Prerequisites
- Docker Desktop (Linux containers) & Docker Compose v2+
- Populated `.env` file (copied from `.env.example`)

### Build, Start & Verify
```powershell
docker compose config --quiet
docker compose up -d --build
docker compose ps
```
- **Application URL:** `http://127.0.0.1:5173/exceptions` (backend runs internally on `backend:8000` behind Nginx `/api/` proxy; SQLite persists in named volume `ledgerloop_data` at `/app/data/ledgerloop.db`).
- **Health & Logs:**
  ```powershell
  Invoke-RestMethod http://127.0.0.1:5173/api/v1/health
  docker compose logs --tail=100
  ```
- **Restart & Safe Shutdown (preserves SQLite volume):**
  ```powershell
  docker compose restart
  docker compose down   # Do NOT pass -v unless you intend to wipe the SQLite volume
  ```
- **Troubleshooting:** If `frontend` shows `502 Bad Gateway`, check `docker compose logs backend` and confirm `backend` is `(healthy)`.

## Documentation Index
- [Judges Pitch](docs/JUDGES_PITCH.md) · [Product Overview](docs/PRODUCT_OVERVIEW.md) · [Judges Q&A](docs/JUDGES_QA.md)
- [3-Minute Demo Script](docs/DEMO_SCRIPT_3MIN.md) · [60-Second Backup Script](docs/DEMO_SCRIPT_60SEC.md)
- [Benchmark Case Study](docs/BENCHMARK_CASE_STUDY.md) · [Live Integration Report](docs/LIVE_INTEGRATION_REPORT.md)
- [Final Audit Report](docs/FINAL_AUDIT_REPORT.md) · [Final Submission Checklist](docs/FINAL_SUBMISSION_CHECKLIST.md)

## Known Limitations & Security Boundaries
- **Advisory only:** No payment execution tools or autonomous financial approvals exist.
- **Local MVP:** No production authentication or multi-tenant isolation is included; add real auth/RBAC before public deployment.
- **Synthetic dataset:** All vendors, invoices, POs, GRNs, and oracle labels are synthetic Acme Distribution data for demonstration and evaluation.
