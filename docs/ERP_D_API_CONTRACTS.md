# LedgerLoop ERP-D — Tax & Compliance API Contracts

All endpoints require authenticated HttpOnly cookies and `X-CSRF-Token` on mutations.

- `GET /api/v1/tax/overview` — Summary metrics + CA validation requirement flag.
- `GET /api/v1/tax/registrations` / `POST /api/v1/tax/registrations` — Multi-location org GSTIN/state registrations (`CONTROLLER`/`FINANCE_ADMIN` + MFA).
- `GET /api/v1/tax/rules`, `GET /api/v1/tax/rules/{rule_id}` — Versioned rules, regimes, categories, regulatory sources.
- `POST /api/v1/tax/rules`, `POST /api/v1/tax/rules/{rule_id}/{review|activate|supersede}`, `POST /api/v1/tax/rules/bootstrap` — Rule lifecycle with maker-checker enforcement (`CONTROLLER`/`FINANCE_ADMIN` + MFA).
- `GET /api/v1/tax/hsn-sac` — Effective-dated HSN and SAC schedules.
- `POST /api/v1/tax/certificates` — Lower/nil deduction certificates (`CONTROLLER`/`FINANCE_ADMIN` + MFA).
- `GET /api/v1/tax/calculations` — List GST & TDS calculations.
- `POST /api/v1/tax/invoices/{invoice_id}/compute-gst` — Deterministic CGST/SGST/UTGST/IGST, inclusive/exclusive, RCM, and ITC computation (`WRITE_ROLES`).
- `POST /api/v1/tax/invoices/{invoice_id}/compute-tds` — Deterministic TDS computation using `min(credit_date, payment_date)` (`WRITE_ROLES`).
- `GET /api/v1/tax/itc`, `PATCH /api/v1/tax/itc/{itc_id}` — ITC eligibility, reversals, and reclaims (`WRITE_ROLES`).
- `GET /api/v1/tax/reconciliation`, `POST /api/v1/tax/reconciliation/gstr2b-import` — GSTR-2B CSV import & matching (`CONTROLLER`/`FINANCE_ADMIN` + MFA).
- `GET /api/v1/reports/gst`, `GET /api/v1/reports/gst/export.csv` — GST Purchase & Liability Register.
- `GET /api/v1/reports/tds`, `GET /api/v1/reports/tds/export.csv` — TDS Deduction Register.
