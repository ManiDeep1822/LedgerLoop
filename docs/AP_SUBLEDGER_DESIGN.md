# LedgerLoop ERP-E — Accounts Payable Subledger Design

## Subledger Invariants

1. **Separated P2P States on `invoices`:** `verification_status`, `tax_review_status`, `exception_status`, `approval_status`, `posting_status`, `payment_status`, and `settlement_status` are stored independently — OCR verification never triggers automatic GL posting.
2. **Atomic Invoice Posting (`post_approved_invoice_to_gl`):**
   - Requires `approval_status == 'approved'` and passes `ensure_tax_rule_authorized_for_posting`.
   - Posts balanced journal via ERP-C `post_source_event` (`idempotency_key = "ap-inv-post-{invoice_id}"`): `DR Expense 5200 / Input GST 1300`, `CR 2100 Accounts Payable / 2200 Output GST RCM / 2300 TDS Payable`.
   - Atomically creates `Payable` with `posted_liability_paise` and `outstanding_paise = posted_liability_paise`.
3. **GL Control Reconciliation (`reconcile_ap_subledger_with_gl`):** Sums `Payable.outstanding_paise` across the tenant and reconciles against GL Account `2100 Accounts Payable` closing balance derived from posted journals.
4. **No Direct Balance Edits:** `PayableAdjustment` (`credit_note`, `debit_note`, `write_off`), `PaymentAllocation`, `PaymentReservation`, and `SettlementEvidence` are the sole mutators of `outstanding_paise` and `reserved_paise`, enforced by `ck_pay_nonneg` (`reserved_paise >= 0`, `settled_paise >= 0`, `outstanding_paise >= 0`).
