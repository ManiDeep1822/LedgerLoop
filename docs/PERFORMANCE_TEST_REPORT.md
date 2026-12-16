# Performance & Concurrency Test Report (ERP-H)

## 1. Test Environment
- **Target:** Live Docker Compose stack (`http://127.0.0.1:5173` -> Nginx -> FastAPI + PostgreSQL 16).
- **Workload:** 120 concurrent authenticated, MFA-verified HTTP GET requests across 12 parallel worker threads (`ThreadPoolExecutor(max_workers=12)`).
- **Endpoints Exercised:**
  - `/api/v1/health/ready`
  - `/api/v1/reports/balance-sheet`
  - `/api/v1/operations/integrity-check`
  - `/api/v1/vendors`
  - `/api/v1/invoices`

## 2. Measured Results
- **Total Requests:** 120
- **Concurrency:** 12 threads
- **Elapsed Time:** 1.86 seconds
- **Throughput:** **64.47 RPS**
- **Median Latency (p50):** **161.8 ms**
- **95th Percentile Latency (p95):** **304.7 ms**
- **HTTP Errors (>=400):** **0** (0.0% error rate)

## 3. Pre-MFA Authorization Gate Observation
- Prior to TOTP MFA enablement/verification, `/api/v1/reports/balance-sheet` and `/api/v1/operations/integrity-check` returned `403 MFA_REQUIRED` (48/120 requests), confirming privileged financial endpoints enforce step-up MFA under concurrent load.
