# Bank Reconciliation Invariants (ERP-F)

1. **Duplicate-Accounting Prevention:**
   - Matching an already-posted `CustomerReceipt` (`journal_id != None`) or already-settled ERP-E `PaymentItem` (`SettlementEvidence.status == "verified"`) sets `match_category = "existing_posted_txn"` and **never creates a second journal** (`ReconciliationMatch.journal_id = None`).
   - Matching an unrecorded ERP-E `PaymentItem` (`unrecorded_settlement`) invokes `record_settlement_evidence` exactly once with `idempotency_key = settle-{payment_item_id}`.
   - Bank fee / adjustment matches (`bank_adjustment`) post `DR 5400 Bank Charges & Fees / CR 1100 Bank` once (`idempotency_key = recon-adj-{match.id}`).
2. **Row Locking & Cumulative Over-Allocation Prevention:**
   - `confirm_reconciliation_match` locks `ReconciliationMatch` and all referenced `BankStatementLine` rows with `SELECT ... FOR UPDATE`, rejecting any confirmation where `matched_paise + add_amt > line_amount` (`409 OVER_ALLOCATION`).
3. **Immutable Posted Journals & Reversal-Only Unmatching:**
   - `unmatch_reconciliation_match` reverses `ReconciliationAllocation`s and decrements `BankStatementLine.matched_paise`. If the match created a `bank_adjustment` journal, it creates a linked `reverse_journal` entry; it never deletes posted journals and preserves full `ReconciliationDecision` audit history.
4. **Tenant Isolation & RBAC:**
   - All 14 ERP-F tables enforce `org_id`, composite `(org_id, ...)` foreign keys, and fail-closed PostgreSQL RLS (`tenant_isolation_policy`).
   - Confirmation and unmatching require `CONTROLLER` or `FINANCE_ADMIN` with verified MFA (`AP_ANALYST` -> `403`).
