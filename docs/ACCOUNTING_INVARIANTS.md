# LedgerLoop ERP-C — Accounting Invariants & Database Enforcement

Every accounting invariant is enforced at **both** the FastAPI service layer (`backend/app/services/accounting.py`) and the PostgreSQL 16 database layer (`backend/alembic/versions/0003_erp_c_accounting.py`).

## Enforced Invariants

| # | Invariant | Service Enforcement | PostgreSQL Enforcement |
| :--- | :--- | :--- | :--- |
| 1 | Balanced functional debits = credits (> 0) | `post_journal` raises `422 JOURNAL_UNBALANCED` | `trg_journals_posted_invariants` (`DEFERRABLE INITIALLY DEFERRED`) |
| 2 | Non-negative & exclusive debit/credit per line | `_validate_and_build_lines` raises `422 INVALID_LINE_DC` | `ck_jline_nonneg`, `ck_jline_dc_exclusive`, `ck_jline_func_dc_exclusive` |
| 3 | Active & postable accounts only | `post_journal` & `_validate_and_build_lines` | `trg_journals_posted_invariants` joins `accounts` |
| 4 | Open period required & date in range | `SELECT ... FOR UPDATE` on `accounting_periods` | `trg_journals_posted_invariants` checks `accounting_periods.status = 'open'` |
| 5 | Posted & reversed journals are immutable | `update_draft_journal` raises `409 JOURNAL_IMMUTABLE` | `trg_journals_immutability` (`BEFORE UPDATE OR DELETE`) |
| 6 | Posted & reversed journal lines are immutable | `update_draft_journal` blocked when not `draft` | `trg_jlines_immutability` (`BEFORE UPDATE OR DELETE`) |
| 7 | Corrections via linked reversal entries | `reverse_journal` creates swapped reversal & links `reversed_by_journal_id` | Trigger permits only `posted -> reversed` with `reversed_by_journal_id IS NOT NULL` and unchanged financial fields |
| 8 | Source posting idempotency | `post_source_event` checks `PostingIdempotencyRecord` | `uq_post_idem_org_key` unique constraint on `(org_id, idempotency_key)` |
| 9 | Concurrent posting vs period closing safety | Both `post_journal` & `transition_period_status` acquire `FOR UPDATE` on `accounting_periods` | Row-level lock serialization + deferred trigger check at `COMMIT` |
| 10 | Tenant isolation on all accounting data | `get_tenant_session` sets `app.current_org_id` | `ENABLE` + `FORCE ROW LEVEL SECURITY` + fail-closed `USING`/`WITH CHECK` policies + composite FKs |
| 11 | Zero floating-point math | `BigInteger` paise + `Decimal(..., ROUND_HALF_UP)` | `BIGINT` & `NUMERIC(18, 6)` columns |
| 12 | Draft exclusion from GL & Trial Balance | `compute_general_ledger` & `compute_trial_balance` filter `status IN ('posted', 'reversed')` | N/A (read-only derivation) |
