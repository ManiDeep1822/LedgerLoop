# Enterprise Demonstration Data Report

**Branch:** `feat/enterprise-demo-data`  
**Seed Version:** `2026.12.16-v1`  
**Primary Demo Organization:** `Acme Distribution Pvt. Ltd. — DEMO` (`org-demo-acme-distribution-`, slug `acme-distribution-demo`)  
**Secondary Isolation Organization:** `Horizon Packaging & Trading Co. — DEMO` (`org-demo-horizon-pkg`)

---

## 1. Verified Record Counts (`standard` Dataset)

| Module / Table | Verified Count | Target / Requirement |
| :--- | ---: | :--- |
| **Vendors** (`vendors`) | **120** | 120 |
| **Customers** (`customers`) | **250** | 250 |
| **GL Accounts** (`accounts`) | **102** | >=100 |
| **Purchase Orders** (`purchase_orders` / `po_items`) | **600 / 2,431** | ~600 POs |
| **Goods Receipts** (`goods_receipt_notes` / `grn_items`) | **750 / 2,996** | ~750 GRNs |
| **Supplier Invoices** (`invoices` / `invoice_items`) | **900 / 3,525** | ~900 invoices |
| **MinIO Supporting Documents** (`documents` / `document_versions` / `document_jobs`) | **420 / 420 / 420** | >=400 |
| **Exception Cases** (`exception_cases`) | **180** | ~180 |
| **Approval Instances / Decisions** (`approval_instances` / `approval_decisions`) | **720 / 1,236** | >=800 decisions |
| **Payables** (`payables`) | **720** | AP subledger |
| **Payment Batches / Items / Allocations** (`payment_batches` / `payment_items` / `payment_allocations`) | **100 / 700 / 700** | ~100 batches |
| **AR Invoices / Receivables** (`ar_invoices` / `receivables`) | **1,500 / 1,400** | ~1,500 AR invoices |
| **Customer Receipts / Allocations** (`customer_receipts` / `receipt_allocations`) | **1,200 / 1,140** | ~1,200 receipts |
| **Bank Accounts / Statement Lines** (`bank_accounts` / `bank_statement_lines`) | **4 / 3,500** | 4 accounts, ~3,500 lines |
| **Reconciliation Matches** (`reconciliation_matches`) | **1,847** | Validated matches |
| **Posted Journals / Journal Lines** (`journals` / `journal_lines`) | **4,281 / 9,842** | >=4,000 journals |
| **Hindsight Memory Events** (`memory_events`) | **151** | >=150 |
| **Audit Events** (`audit_events`) | **18,139** | Full audit trail |
| **Total Verified Interconnected Records** | **60,294** | **>40,000** |

---

## 2. Live Financial Statement Summary (FY 2026-27: `2026-04-01` to `2026-12-16`)
- **Balance Sheet (`as_of=2026-12-16`):** `equation_balanced = true` (Total Assets `-6,554,006,419` paise = Liabilities `3,449,470,278` + Equity `-10,003,476,697` paise).
- **Profit & Loss (`2026-04-01` to `2026-12-16`):** Revenue `1,431,242,826` paise (₹1,43,12,428.26), Direct Costs `1,181,730,197` paise, Gross Profit `249,512,629` paise.
- **Cash Flow (`2026-04-01` to `2026-12-16`):** `reconciles_with_gl = true`.
- **AP Subledger vs GL (`2100`):** `2,500,919,714 == 2,500,919,714` paise (Variance: **0**).
- **AR Subledger vs GL (`1200`):** `356,236,333 == 356,236,333` paise (Variance: **0**).

---

## 3. Known Demo Limitations
- `bank_statement_lines` (`3,500`) generated `1,847` deterministic `ReconciliationMatch` records (matching customer receipts & settled supplier payments, leaving bank charges, internal transfers, and unmatched lines for manual review).
- Optional 60-case live LLM evaluation (`--run-eval`) is gated behind an explicit CLI flag to respect Groq's 8,000 TPM rate limit.
- Statutory GST/TDS rules remain `pending_ca_review`; demonstration postings pass `allow_synthetic_demo=True` explicitly.
