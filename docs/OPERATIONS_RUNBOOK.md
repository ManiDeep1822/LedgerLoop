# Operations Runbook (ERP-H)

## 1. Health & Readiness Checks
- **Liveness (`/api/v1/health/live`):** Confirms FastAPI process is responsive (`200 {"status": "live"}`).
- **Readiness (`/api/v1/health/ready`):** Executes `SELECT 1` against PostgreSQL and checks `worker_heartbeats` freshness (<60s). Returns `503` if the database is unreachable.
- **Prometheus Metrics (`/api/v1/metrics`):** Exposes `ledgerloop_up`, `ledgerloop_worker_healthy`, `ledgerloop_worker_processed_jobs_total`, and `ledgerloop_rate_limit_buckets`.

## 2. Financial Integrity Verification
- Authenticated `FINANCE_ADMIN` / `APPROVER` / `VIEWER` users (with MFA verified) can call `GET /api/v1/operations/integrity-check`.
- Verifies:
  1. Every posted/reversed journal balances (`SUM(debit_paise) == SUM(credit_paise)`).
  2. Balance Sheet satisfies `Assets = Liabilities + Equity`.
  3. Cash Flow closing cash reconciles with GL cash accounts.
  4. AP subledger matches GL AP Control (`2100`).
  5. AR subledger matches GL AR Control (`1200`).

## 3. Incident Triage
- **Document Worker Stale:** Check `docker compose logs worker` and ClamAV/MinIO connectivity; jobs with expired 60s leases are automatically reclaimed.
- **Rate Limit Lockout:** Inspect `rate_limit_buckets` table in PostgreSQL; legitimate lockouts expire automatically after the sliding window (`60s`).
- **Email Delivery Failures:** Query `email_deliveries` (under tenant RLS) for `status` (`failed` / `blocked_unconfigured`) and `last_error`.
