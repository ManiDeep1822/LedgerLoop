# LedgerLoop ERP-C — Accounting Engine Architecture

## Overview

ERP-C adds a deterministic, tenant-isolated double-entry accounting engine to LedgerLoop on PostgreSQL 16 + FastAPI + React/TypeScript. All monetary amounts are stored as integer minor units (`BigInteger` paise) and converted using `Decimal(..., ROUND_HALF_UP)` with `Numeric(18, 6)` exchange rates. Floating-point arithmetic is prohibited.

## Core Entities (`alembic/versions/0003_erp_c_accounting.py`)

| Table | Purpose | Key Isolation & Integrity Controls |
| :--- | :--- | :--- |
| `accounts` | Tenant-specific hierarchical Chart of Accounts (`asset`, `liability`, `equity`, `income`, `expense`) | `org_id` + fail-closed RLS; unique `(org_id, code)`; composite parent FK `(org_id, parent_account_id)` |
| `fiscal_years` | Configurable fiscal years (`open`, `closed`) | `org_id` + fail-closed RLS; unique `(org_id, name)`; overlap guard |
| `accounting_periods` | Monthly or custom periods within a fiscal year (`open`, `closed`, `locked`) | `org_id` + fail-closed RLS; composite FK `(org_id, fiscal_year_id)`; row-level `FOR UPDATE` locking |
| `journals` | Journal headers (`manual`, `opening_balance`, `source_linked`, `adjustment`, `reversal`) | `org_id` + fail-closed RLS; unique `(org_id, journal_number)`; composite FK `(org_id, period_id)` |
| `journal_lines` | Double-entry debit/credit lines in transaction and functional currency | `org_id` + fail-closed RLS; composite FKs to `journals` and `accounts`; `CHECK` constraints for non-negative & exclusive D/C |
| `posting_idempotency_records` | Deduplicates source-linked automated postings | `org_id` + fail-closed RLS; unique `(org_id, idempotency_key)` |

## Posting & Concurrency Flow

```
Client / Future AP-AR Source Event
  │
  ▼
post_journal() / post_source_event()
  ├─ 1. Check PostingIdempotencyRecord (return existing journal if already posted)
  ├─ 2. SELECT ... FOR UPDATE on journals row & accounting_periods row
  ├─ 3. Verify period.status == "open" & transaction_date within [start_date, end_date]
  ├─ 4. Verify maker-checker policy (if enabled: posted_by != created_by)
  ├─ 5. Validate every line's account (same org, active, is_postable=True, currency_restriction)
  ├─ 6. Convert minor units via Decimal ROUND_HALF_UP -> functional_debit_paise / functional_credit_paise
  ├─ 7. Verify sum(functional_debit) == sum(functional_credit) > 0
  ├─ 8. Transition journal.status = "posted" & record AuditEvent
  └─ 9. PostgreSQL COMMIT fires DEFERRABLE INITIALLY DEFERRED trigger trg_journals_posted_invariants
```

## AI & Hindsight Safety Boundary

Hindsight institutional memory and Groq LLM recommendations remain strictly advisory. Neither Hindsight nor Groq can create posted journals, alter GL balances, reopen/close periods, or bypass deterministic validation.
