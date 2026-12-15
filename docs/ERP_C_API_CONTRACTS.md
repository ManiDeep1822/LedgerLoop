# LedgerLoop ERP-C — Accounting API Contracts

All routes are mounted under `/api/v1`, require authenticated HttpOnly JWT cookies + tenant membership, and require `X-CSRF-Token` on mutating requests.

## Chart of Accounts

- `GET /api/v1/accounting/accounts?account_type=&status=&postable_only=` — List tenant GL accounts ordered by `code`. (Any active member)
- `POST /api/v1/accounting/accounts/bootstrap-template` — Idempotently seed `india_standard` starter COA with zero fake balances. (`CONTROLLER`, `FINANCE_ADMIN` + MFA)
- `POST /api/v1/accounting/accounts` — Create GL account; validates parent type match and unique `(org_id, code)`. (`CONTROLLER`, `FINANCE_ADMIN` + MFA)
- `PATCH /api/v1/accounting/accounts/{account_id}` — Update name, parent (rejects circular chains), postable/control flags, currency restriction, or `active`/`archived` status. (`CONTROLLER`, `FINANCE_ADMIN` + MFA)
- `DELETE /api/v1/accounting/accounts/{account_id}` — Delete unused account; returns `409 ACCOUNT_IN_USE` or `409 ACCOUNT_HAS_CHILDREN` if referenced. (`CONTROLLER`, `FINANCE_ADMIN` + MFA)

## Fiscal Years & Accounting Periods

- `GET /api/v1/accounting/fiscal-years` — List fiscal years and their periods.
- `POST /api/v1/accounting/fiscal-years` — Create fiscal year and auto-generate monthly (or custom non-overlapping) periods. (`CONTROLLER`, `FINANCE_ADMIN` + MFA)
- `GET /api/v1/accounting/periods?status=` — List accounting periods.
- `POST /api/v1/accounting/periods/{period_id}/close` — Close an open period (`FOR UPDATE`). (`CONTROLLER`, `FINANCE_ADMIN` + MFA)
- `POST /api/v1/accounting/periods/{period_id}/reopen` — Reopen a closed (non-locked) period. (`CONTROLLER`, `FINANCE_ADMIN` + MFA)
- `POST /api/v1/accounting/periods/{period_id}/lock` — Permanently lock a closed period. (`CONTROLLER`, `FINANCE_ADMIN` + MFA)

## Journals

- `GET /api/v1/accounting/journals?status=&period_id=&page=&page_size=` — Paginated journal list.
- `POST /api/v1/accounting/journals` — Create draft journal (`manual`, `opening_balance`, `source_linked`, `adjustment`, `reversal`). (`AP_ANALYST`, `AP_LEAD`, `CONTROLLER`, `FINANCE_ADMIN`)
- `GET /api/v1/accounting/journals/{journal_id}` — Get journal header, lines, and balance status.
- `PATCH /api/v1/accounting/journals/{journal_id}` — Edit draft journal; returns `409 JOURNAL_IMMUTABLE` if posted/reversed. (`AP_ANALYST`, `AP_LEAD`, `CONTROLLER`, `FINANCE_ADMIN`)
- `POST /api/v1/accounting/journals/{journal_id}/post` — Validate invariants & post atomically (`require_maker_checker` optional flag). (`AP_LEAD`, `CONTROLLER`, `FINANCE_ADMIN`)
- `POST /api/v1/accounting/journals/{journal_id}/reverse` — Create & post linked reversal journal in an open period. (`AP_LEAD`, `CONTROLLER`, `FINANCE_ADMIN`)

## General Ledger & Trial Balance

- `GET /api/v1/accounting/ledger?account_id=&from_date=&to_date=&page=&page_size=` — Account opening balance, period debits/credits, running balance, and closing balance.
- `GET /api/v1/accounting/ledger/export.csv?account_id=&from_date=&to_date=` — Download CSV export of the account ledger.
- `GET /api/v1/reports/trial-balance?period_id=&from_date=&to_date=` — Database-derived trial balance (`is_balanced`, closing DR/CR totals, P&L & Balance Sheet summary). Draft journals excluded.
