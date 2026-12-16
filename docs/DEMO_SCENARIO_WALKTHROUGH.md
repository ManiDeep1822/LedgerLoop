# Enterprise Demo Scenario Walkthrough

1. **Executive Dashboard & Financial Statements (`2026-04-01` to `2026-12-16`):**
   - Open `/` and `/reports/balance-sheet`, `/reports/profit-loss`, `/reports/cash-flow`, `/reports/ratios`.
   - Observe ₹1.43 Cr+ YTD revenue, 102 GL accounts, balanced Balance Sheet (`A = L + E`), and drill-down to posted journals.
2. **Master Data & Procure-to-Pay (`/vendors`, `/purchase-orders`, `/goods-receipts`, `/invoices`):**
   - Inspect 120 Indian B2B vendors (masked PAN/bank, MSME badges, valid synthetic GSTINs), 600 POs, 750 GRNs (partial & multi-GRN deliveries), and 900 supplier invoices.
3. **Document Inbox & OCR Pipeline (`/documents`):**
   - Preview 420 watermarked PDFs, scanned PDFs, PNG/JPEG invoices, and CSVs stored in private MinIO, including ClamAV + pdfplumber + Tesseract OCR outputs.
4. **Approvals, AP Subledger & Payment Batches (`/approvals`, `/payables`, `/payment-batches`):**
   - Review 1,236 maker-checker approval decisions, 720 payables (open, partially paid, paid), and 100 payment batches with bank confirmation documents.
5. **Accounts Receivable & Bank Reconciliation (`/customers`, `/ar-invoices`, `/ar-receipts`, `/banking`, `/reconciliation`):**
   - Explore 250 customers, 1,500 AR invoices, 1,200 receipts (partial, advances, reversals, write-offs), 4 fictional bank accounts, 3,500 statement lines with exact running balances, and 1,847 reconciliation matches.
6. **Exception Queue & Hindsight Learning (`/exceptions`, `/memory`, `/learning-lab`):**
   - Review 180 matching-derived exception cases and 151 structured Hindsight `MemoryEvent` records (including superseded Q1 legacy rules and live proposal `PROP-E3FE26E59C`).
