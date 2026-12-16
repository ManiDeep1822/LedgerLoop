# Enterprise Demonstration Data Report (Audited & Calibrated)

**Branch:** `feat/enterprise-demo-data`  
**Seed Version:** `2026.12.16-v1`  
**Primary Demo Organization:** `Acme Distribution Pvt. Ltd. — DEMO` (`org-demo-acme-fy2627`, slug `acme-distribution-demo`)  
**Archived Prior Demo Org:** `org-demo-acme-distribution-` (slug `acme-distribution-demo-v1`, preserved untouched)  
**Secondary Isolation Organization:** `Horizon Packaging & Trading Co. — DEMO` (`org-demo-horizon-pkg`)

---

## 1. Root-Cause Analysis of Original Negative Balances
Investigation of `org-demo-acme-distribution-` (`acme-distribution-demo-v1`) confirmed the **accounting and reporting engines were accurate**; the negative balances originated in `demo_seed/` due to:
1. **Inverted AP vs. AR Scale:** `procurement.py` generated ₹13.20 Cr of supplier invoices while `receivables.py` generated only ₹1.43 Cr of customer revenue, resulting in a `-₹12.40 Cr` net loss and `-₹10.00 Cr` equity.
2. **Cash Account Routing Mismatch:** Opening cash (₹1.00 Cr) was split across `1101..1104`, whereas AP/AR services posted settlements/receipts to `1100` (`Cash & Bank`), driving `1100` to `-₹9.18 Cr` and leaving `compute_cash_flow` opening cash at `0`.
3. **Starter COA Code Collisions:** `seed_starter_coa` already defines `1300` (`Input GST Receivable`), `3100` (`Retained Earnings`), and `3200` (`Opening Balance Offset`), colliding with the initial opening-balance lines.

---

## 2. Before-and-After Financial Statements (`2026-04-01` to `2026-12-16`)

| Metric | Before (`org-demo-acme-distribution-`) | After (`org-demo-acme-fy2627`) |
| :--- | ---: | ---: |
| **Total Assets** | `-₹6,55,40,064.19` (`-₹6.55 Cr`) | **`+₹4,25,74,498.21` (`+₹4.26 Cr`)** |
| **Total Liabilities** | `₹3,44,94,702.78` (`₹3.45 Cr`) | **`₹1,67,87,689.30` (`₹1.68 Cr`)** |
| **Total Equity** | `-₹10,00,34,766.97` (`-₹10.00 Cr`) | **`+₹2,57,86,808.91` (`+₹2.58 Cr`)** |
| **Closing Cash (`1100`)** | `-₹10,82,39,339.49` (`-₹10.82 Cr`) | **`+₹2,01,41,361.03` (`+₹2.01 Cr`)** |
| **YTD Revenue (`4100`)** | `₹1,43,12,428.26` (`₹1.43 Cr`) | **`₹3,28,35,878.07` (`₹3.28 Cr`)** |
| **Accounts Payable (`2100`)** | `₹2,50,09,197.14` (`₹2.50 Cr`) | **`₹13,43,090.60` (`₹13.43 L`)** |
| **Accounts Receivable (`1200`)** | `₹35,62,363.33` (`₹35.62 L`) | **`₹53,66,614.09` (`₹53.67 L`)** |
| **Balance Sheet Equation Diff** | `0` (`balanced = true`) | **`0` (`balanced = true`)** |

---

## 3. Verified Database Record Counts (`org-demo-acme-fy2627`)

| Module / Table | Verified Count | Notes |
| :--- | ---: | :--- |
| **Vendors / Customers / GL Accounts** | **120 / 250 / 111** | Starter COA + branch/OpEx sub-accounts (`1350`, `3300`, `5230..5280`) |
| **Purchase Orders / GRNs / Supplier Invoices** | **600 / 750 / 900** | Multi-GRN, partial, direct-expense, credit/debit notes |
| **MinIO Supporting Documents** | **420** | Watermarked PDFs, scanned PDFs, PNG/JPEG, CSVs |
| **Exception Cases** | **180** | Derived from real PO/GRN/invoice discrepancies |
| **Approval Decisions / Payables** | **973 / 720** | Maker-checker enforced |
| **Payment Batches / Payment Allocations** | **115 / 1,050** | Two-pass partial + full settlements |
| **AR Invoices / Receivables / Customer Receipts** | **1,500 / 1,440 / 1,400** | Partial, advances, overpayments, write-offs, reversals |
| **Bank Accounts / Statement Lines / Recon Matches** | **4 / 3,800 / 2,399** | Running balances verified; unmatched lines preserved |
| **Posted Journals / Journal Lines** | **4,879 / 11,041** | Zero unbalanced posted journals |
| **Hindsight Memory Events** | **151** | `ledgerloop-demo-6411ea-2026` (18 live recalled items verified) |
| **Core Record Total (excluding child line items)** | **32,803** | Full interconnected dataset |

---

## 4. Remaining Limitations (Reported Honestly)
- **YTD Revenue & Gross Margin:** YTD revenue reached **₹3.28 Cr** (with `₹3.45 Cr` operating expenses because `post_approved_invoice_to_gl` posts supplier inventory purchases to `5200 Operating Expenses` when an inventory/COGS module is not implemented).
- **Volume Variance vs. Stretch Targets:** `journal_lines` reached **11,041** (vs. 12,000 stretch target) and `reconciliation_matches` reached **2,399** (vs. 3,000 stretch target; 1,401 statement lines remain unmatched/bank-fee/transfer candidates for manual review).
- **Statutory Tax Gate:** Indian GST/TDS rules remain `pending_ca_review`; demo postings pass `allow_synthetic_demo=True` explicitly.
