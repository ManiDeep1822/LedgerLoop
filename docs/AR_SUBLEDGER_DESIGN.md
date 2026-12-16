# Accounts Receivable Subledger Design (ERP-F)

## 1. Separation of Lifecycle States
LedgerLoop enforces distinct, server-side states for every customer invoice (`ARInvoice`) and receivable (`Receivable`):
- **Approval State (`approval_status`):** `draft` -> `approved` / `cancelled`. Approving an invoice never recognizes revenue or posts accounting journals.
- **Tax State (`tax_status`):** `uncalculated` -> `calculated` | `unsupported` | `pending_ca_review`. Reuses ERP-D GST rules (`HSNClassification`, `SACClassification`, `OrgTaxRegistration`, `TaxRuleVersion`, `RegulatorySource`) and blocks `pending_ca_review` unless `allow_synthetic_demo=True`.
- **Revenue Recognition (`revenue_status`):** `unrecognized` -> `recognized`. Triggered explicitly via `POST /api/v1/ar/invoices/{id}/recognize-revenue`, posting `DR 1200 Accounts Receivable / CR 4100 Operating Revenue (+ CR 2200 Output GST Payable)` atomically via ERP-C `post_source_event` (`idempotency_key = ar-rev-{inv.id}`).

## 2. Subledger Balance Derivation
`Receivable.outstanding_paise` is never edited directly; it is deterministically recomputed on every receipt allocation, credit/debit note, write-off, or reversal:
```
outstanding_paise = posted_paise + debit_adj_paise - credit_adj_paise - allocated_receipt_paise - writeoff_paise
```

## 3. Receipts, Advances, Overpayments & Reversals
- **Partial & Multi-Invoice Receipts:** `POST /api/v1/ar/receipts` and `POST /api/v1/ar/receipts/{id}/allocate` lock `CustomerReceipt` and target `Receivable` rows with `SELECT ... FOR UPDATE`, supporting 1-receipt-to-N-invoices and multiple partial receipts per invoice.
- **Unapplied Cash & Customer Credits:** Any unallocated receipt remainder (advance or overpayment) credits `2250 Unapplied Customer Cash` and creates a `CustomerCredit` record. Subsequent allocation reclassifies `DR 2250 / CR 1200`.
- **Credit Notes & Write-Offs:** `ARCreditNote` (`credit_note`, `debit_note`, `write_off`) posts balanced journals (`5410 Bad Debt Write-Off`, `4100`, `2200`, `1200`) and updates `Receivable` atomically.
- **Receipt Reversal:** `POST /api/v1/ar/receipts/{id}/reverse` marks `ReceiptAllocation` rows reversed, restores `Receivable.outstanding_paise`, exhausts linked `CustomerCredit`, and invokes ERP-C `reverse_journal` without deleting posted journals.

## 4. GL Control Reconciliation
`GET /api/v1/reports/ar-gl-reconciliation` compares `SUM(Receivable.outstanding_paise)` against posted `1200 Accounts Receivable` net debit balance (`variance_paise == 0`) alongside `Payable` vs `2100 Accounts Payable`.
