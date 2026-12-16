# Enterprise Demo Scenario Walkthrough (Calibrated FY 2026-27)

1. **Executive Dashboard & Financial Statements (`2026-04-01` to `2026-12-16`):**
   - Open `/` and `/reports/balance-sheet`, `/reports/profit-loss`, `/reports/cash-flow`, `/reports/ratios`.
   - Observe **+₹4.26 Cr Total Assets**, **+₹2.58 Cr Positive Equity**, **+₹2.01 Cr Closing Cash (`1100`)**, **₹3.28 Cr YTD Revenue**, 111 GL accounts, balanced Balance Sheet (`A = L + E`, diff `0`), and drill-down to 4,879 posted journals.
2. **Master Data & Procure-to-Pay (`/vendors`, `/purchase-orders`, `/goods-receipts`, `/invoices`):**
   - Inspect 120 Indian B2B vendors (masked PAN/bank, MSME badges, valid synthetic GSTINs), 600 POs, 750 GRNs, and 900 supplier invoices.
3. **Document Inbox & OCR Pipeline (`/documents`):**
   - Preview 420 watermarked PDFs, scanned PDFs, PNG/JPEG invoices, and CSVs stored in private MinIO, including ClamAV + pdfplumber + Tesseract OCR outputs.
4. **Approvals, AP Subledger & Payment Batches (`/approvals`, `/payables`, `/payment-batches`):**
   - Review 973 maker-checker approval decisions, 720 payables (`₹13.43 L` open AP reconciling to GL `2100`), and 115 payment batches with 1,050 payment allocations.
5. **Accounts Receivable & Bank Reconciliation (`/customers`, `/ar-invoices`, `/ar-receipts`, `/banking`, `/reconciliation`):**
   - Explore 250 customers, 1,500 AR invoices (`₹53.67 L` open AR reconciling to GL `1200`), 1,400 receipts, 4 fictional bank accounts, 3,800 statement lines, and 2,399 reconciliation matches.
6. **Exception Queue & Hindsight Learning (`/exceptions`, `/memory`, `/learning-lab`):**
   - Review 180 matching-derived exception cases and 151 structured Hindsight `MemoryEvent` records retained to `ledgerloop-demo-6411ea-2026` (18 recalled in live query; live proposal `PROP-2C84F88579`).
