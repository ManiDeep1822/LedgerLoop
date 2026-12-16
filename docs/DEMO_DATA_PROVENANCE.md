# Demo Data Provenance & Licensing Manifest

## 1. Primary Empirical Dataset
- **Name:** Online Retail
- **Author / Year:** Chen, D. (2015)
- **Repository:** UCI Machine Learning Repository (`https://archive.ics.uci.edu/dataset/352/online+retail`)
- **DOI:** `10.24432/C5BW33`
- **License:** Creative Commons Attribution 4.0 International (**CC BY 4.0**)
- **Download Date:** `2026-12-16`
- **Extracted Profile (`backend/scripts/demo_seed/uci_profile.json`):**
  - Total raw rows analyzed: `541,909`
  - Unique non-cancellation invoices: `22,064` | Unique customers: `4,372`
  - Observed cancellation/return rate: `1.71%`
  - Monthly transaction seasonality weights (Apr–Dec): Apr `29,916`, May `37,030`, Jun `36,874`, Jul `39,518`, Aug `35,284`, Sep `50,226`, Oct `60,742`, Nov `84,711`, Dec `68,006`.
- **Transformations Applied:**
  - Derived monthly procurement/sales pacing, quantity tiers, line-item counts, and return/credit-note rates from `uci_profile.json`.
  - Adapted descriptions into **350 fictional Indian B2B distribution SKUs** across 9 categories (Office Consumables, Industrial Safety, Electrical, Packaging, IT Accessories, Warehouse Supplies, Logistics, Facility Maintenance, Professional Services) denominated in **INR (integer paise)** for FY 2026-27 (`2026-04-01` to `2027-03-31`).
  - No historical UK customer/order records are presented as real Indian transactions.

## 2. Official Tax & Accounting Reference Sources
- **CBIC GST Portal:** `https://taxinformation.cbic.gov.in/`
- **GST Portal:** `https://www.gst.gov.in/`
- **Income Tax Department:** `https://www.incometax.gov.in/`
- **Functional Reference:** ERPNext (`https://docs.frappe.io/erpnext/`) and Zoho Books India (`https://www.zoho.com/in/books/`).

## 3. Synthetic Data Safeguards
- All emails use reserved `@acme-demo.example.com`, `@vendor-demo.example.com`, and `@customer-demo.example.com` domains.
- All GSTINs/PANs/bank accounts/IFSCs are synthetically generated with masked representations (`XXXXXX4001`, `DEMO0000101`).
- Every generated document in MinIO carries the banner **`DEMONSTRATION / NOT VALID FOR PAYMENT OR TAX FILING`**.
- Statutory tax rules remain `pending_ca_review`; never automatically marked CA-approved.
