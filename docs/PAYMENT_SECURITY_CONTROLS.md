# LedgerLoop ERP-E — Payment Security Controls

1. **Tenant Isolation:** All 14 ERP-E tables enforce `org_id`, fail-closed PostgreSQL RLS (`ENABLE` + `FORCE ROW LEVEL SECURITY`), `ledgerloop_app` non-owner role access, and composite tenant-scoped FKs.
2. **Maker-Checker & Identity Separation:**
   - Approval submitter cannot approve any step (`403 MAKER_CHECKER_VIOLATION`).
   - Same user identity cannot approve multiple sequential steps in one `ApprovalInstance` (`403 DUPLICATE_IDENTITY_APPROVAL`).
   - Payment batch `maker_user_id` cannot authorize their own batch (`403 MAKER_CHECKER_VIOLATION`).
3. **Step-Up MFA:** `CONTROLLER` and `FINANCE_ADMIN` actions (approval decisions, workflow publishing, GL adjustments, batch authorization, settlement reversal) require `mfa_verified=True`.
4. **Bank Detail Freeze:** `frozen_hash` captures vendor masked account & IFSC at batch creation; any bank detail modification invalidates authorization (`409 PAYMENT_DETAILS_CHANGED`).
5. **Concurrency & Idempotency:** `SELECT ... FOR UPDATE` on `Payable` rows prevents concurrent overpayment; unique `(org_id, idempotency_key)` prevents duplicate allocations, GL postings, and settlement confirmations.
6. **AI Safety Boundary:** Hindsight and Groq remain strictly advisory and cannot approve invoices, post GL journals, authorize batches, or settle payments. No PAN, bank account numbers, or credentials are sent to external AI providers.
7. **Demonstration Boundary:** Only generic CSV demonstration exports are supported; no live NEFT/RTGS or banking API execution exists.
