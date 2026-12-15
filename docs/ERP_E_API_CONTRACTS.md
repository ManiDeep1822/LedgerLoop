# LedgerLoop ERP-E — API Contracts

All endpoints require authenticated HttpOnly cookies and `X-CSRF-Token` on mutations.

## Approvals & Workflows
- `GET /api/v1/approvals?status=` / `GET /api/v1/approvals/{id}` — Approval inbox & step/decision detail.
- `POST /api/v1/approvals/invoices/{invoice_id}/submit` — Submit verified, exception-free invoice (`WRITE_ROLES`).
- `POST /api/v1/approvals/{instance_id}/decide` — Record `approved` or `rejected` (`AP_LEAD`, `CONTROLLER`, `FINANCE_ADMIN` + MFA).
- `GET /api/v1/approval-workflows` / `POST /api/v1/approval-workflows` — List & publish immutable workflow versions (`CONTROLLER`, `FINANCE_ADMIN` + MFA).
- `GET /api/v1/delegations` / `POST /api/v1/delegations` — Time-bounded approval delegations.

## Accounts Payable Subledger
- `GET /api/v1/payables?status=` / `GET /api/v1/payables/{id}` — AP subledger list & detail.
- `GET /api/v1/payables/aging?as_of=` — Aging buckets (`current`, `1_30`, `31_60`, `61_90`, `90_plus`).
- `GET /api/v1/vendors/{vendor_id}/statement` — Vendor liability & settlement statement.
- `POST /api/v1/invoices/{invoice_id}/post-to-gl` — Post approved invoice to GL (`AP_LEAD`, `CONTROLLER`, `FINANCE_ADMIN`).
- `POST /api/v1/payables/{payable_id}/adjustments` — Post `credit_note` / `debit_note` / `write_off` (`CONTROLLER`, `FINANCE_ADMIN` + MFA).
- `GET /api/v1/reports/accounts-payable` — Subledger vs GL Account `2100` reconciliation & aging.

## Payment Batches & Settlement
- `GET /api/v1/payments?status=` / `GET /api/v1/payments/{id}` — List & inspect batches, items, exports, settlements.
- `POST /api/v1/payments` — Create draft batch & active `PaymentReservation`s (`WRITE_ROLES`).
- `POST /api/v1/payments/{id}/submit` — Submit draft batch (`WRITE_ROLES`).
- `POST /api/v1/payments/{id}/authorize` — Maker-checker authorization (`CONTROLLER`, `FINANCE_ADMIN` + MFA).
- `POST /api/v1/payments/{id}/export` — Generate `generic_csv_demo` export with SHA-256 & repeat-export warning (`AP_LEAD`, `CONTROLLER`, `FINANCE_ADMIN`).
- `POST /api/v1/payments/{id}/cancel` — Cancel & release active reservations.
- `POST /api/v1/payments/{id}/settlements` — Record verified or failed settlement evidence & post settlement journal (`AP_LEAD`, `CONTROLLER`, `FINANCE_ADMIN`).
- `POST /api/v1/payments/settlements/{evidence_id}/reverse` — Reverse verified settlement journal & restore payable (`CONTROLLER`, `FINANCE_ADMIN` + MFA).
