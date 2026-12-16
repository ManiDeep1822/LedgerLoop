# Hindsight Organizational Intelligence Architecture (ERP-G)

## 1. Enterprise Memory Events (`memory_events`)
`record_memory_event` in `backend/app/services/intelligence.py` captures structured, PII-sanitized institutional memory across modules (`procurement`, `invoice_exception`, `tax`, `approval`, `ap`, `ar`, `recon`), retaining to each tenant's isolated Hindsight bank (`get_tenant_bank_id(session, org_id)`) via `HindsightAdapter.retain_resolution`. Sensitive identifiers (8–18 digit bank accounts and PANs) are redacted via `_sanitize_for_ai` before external transmission.

## 2. Lifecycle, Supersession & Precedence
- **Supersession (`supersede_memory_event`):** Marks obsolete precedents `superseded` only after replacement Hindsight retention succeeds (`retention_status == "synchronized"`).
- **Decision Precedence (`evaluate_policy_precedence`):** Enforces:
  1. Statutory Requirements
  2. Organization Policies
  3. Financial Accounting Invariants
  4. Approval & Maker-Checker Controls
  5. Hindsight Historical Experience (Advisory)
  Stale policy versions, outdated tax rule versions, and superseded events are explicitly classified as `inapplicable_precedents`.

## 3. Read-Only Financial Assistant & Anomaly Scanner
- **Financial Assistant (`answer_financial_question`):** Calls predefined, tenant-scoped analytics tools (`reporting.py`) + active `MemoryEvent` precedents + Groq synthesis (with deterministic fallback). Never executes unrestricted SQL or write actions, separates **Financial Facts**, **Historical Precedent**, and **Advisory Recommendation**, and ignores prompt-injection patterns.
- **Proactive Anomaly Detection (`scan_anomalies`):** Flags repeated vendor exceptions, statistical invoice amount outliers (`> 2x` vendor mean), overdue receivables, and tax variances for human review.
