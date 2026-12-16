# ERP-G API Contracts (`/api/v1`)

## Financial Reporting & Executive Dashboard
- `GET /dashboard?from_date&to_date` — Database-derived executive KPIs, cash trends, vendor/customer concentration.
- `GET /reports/balance-sheet?as_of&compare_as_of&format=json|csv` — Balance Sheet + `Assets == Liabilities + Equity` check.
- `GET /reports/profit-loss?from_date&to_date&compare_from&compare_to&format=json|csv` — Profit & Loss statement.
- `GET /reports/cash-flow?from_date&to_date&format=json|csv` — Direct-method Cash Flow + GL cash reconciliation + internal transfer exclusion.
- `GET /reports/financial-ratios?as_of&from_date&to_date` — Current, quick, working capital, margins, DSO, DPO (with zero-denominator handling).
- `GET /reports/drilldown?account_id&from_date&to_date` — Posted journal lines for any Balance Sheet / P&L account.

## Enterprise Hindsight Intelligence, Assistant & Anomalies
- `GET /memory/events?module` — List structured cross-module `MemoryEvent` records.
- `POST /memory/events` — Record & retain a verified `MemoryEvent` (`AP_LEAD` / `CONTROLLER` / `FINANCE_ADMIN`).
- `POST /memory/events/{id}/supersede` — Supersede obsolete memory event (with optional verified replacement; `CONTROLLER` / `FINANCE_ADMIN`).
- `GET /intelligence/precedence?policy_version&tax_rule_version` — Evaluate active vs stale/superseded precedents.
- `GET /intelligence/summary` — Memory event, anomaly, and assistant query counts.
- `POST /intelligence/assistant/ask` — Read-only, citation-backed financial assistant (zero SQL/write execution).
- `GET /intelligence/assistant/history` — Recent tenant assistant queries & citations.
- `GET /intelligence/anomalies`, `POST /intelligence/anomalies/scan`, `POST /intelligence/anomalies/{id}/review` — Proactive anomaly scan & human review.
