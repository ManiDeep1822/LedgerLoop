# Bank Reconciliation Architecture (ERP-F)

## 1. Organization Bank Accounts
- `BankAccount` stores `account_number_encrypted` (Fernet/AES via `encrypt_mfa_secret`), `account_number_masked` (`****5544`), validated 11-character `ifsc_code`, and linked postable `gl_account_id` (default `1100`).
- Sensitive changes (`request-change` / `approve-change`) require strict maker-checker separation (`checker_user_id != maker_user_id`).

## 2. CSV Statement Ingestion & Quarantine
`POST /api/v1/banking/statements/import` (`import_bank_statement_csv` in `backend/app/services/banking.py`):
1. Computes SHA-256 of the raw CSV and rejects duplicate imports per `(org_id, bank_account_id, sha256)` (`409 DUPLICATE_STATEMENT_IMPORT`).
2. Validates required columns (`txn_date`, `description`), non-negative mutually exclusive debit/credit amounts using `Decimal`, and arithmetic continuity (`opening_balance + credits - debits == closing_balance` and row-by-row `running_balance`). Malformed or unbalanced files are saved with `status = "quarantined"` and never enter reconciliation.
3. Preserves all legitimate transactions (including same-date + same-amount lines) while flagging `duplicate_candidate_of_id` via transaction fingerprint.

## 3. Deterministic Matching & Hindsight Intelligence
- `POST /api/v1/reconciliation/run` matches unmatched/partially-matched `BankStatementLine`s against `CustomerReceipt`s (credit lines) and ERP-E `PaymentItem`s (debit lines) using UTR (`+0.60`), payment/receipt reference (`+0.25–0.35`), exact/tolerant amount (`+0.15–0.30`), and date window (`+0.10`).
- Ambiguous matches (close competing candidates) are flagged in `explanation` and always require human confirmation.
- **Hindsight Integration:** `recall_reconciliation_precedents` queries the tenant-isolated Hindsight bank (`get_tenant_bank_id(session, org_id)`), and `_retain_reconciliation_learning` retains verified confirmations/rejections. `_sanitize_for_ai` redacts 8–18 digit account numbers and PANs before any external AI call. Hindsight is strictly advisory and cannot confirm matches, alter balances, or post journals.
