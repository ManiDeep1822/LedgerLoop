# ERP-F API Contracts (`/api/v1`)

## Customers
- `GET /customers` — List/search/filter tenant customers (PAN masked).
- `POST /customers` — Create customer (validates GSTIN/PAN, encrypts PAN).
- `GET /customers/{id}` — Get customer detail.
- `PATCH /customers/{id}` — Update customer fields.
- `POST /customers/{id}/archive` — Archive customer (blocked if open receivables exist).
- `GET /customers/{id}/statement` — Customer statement & credit utilization.

## Accounts Receivable
- `GET /ar/invoices`, `POST /ar/invoices`, `GET /ar/invoices/{id}`
- `POST /ar/invoices/{id}/compute-tax` — Output GST calculation via ERP-D tax engine.
- `POST /ar/invoices/{id}/approve` — Approve invoice (does not post revenue).
- `POST /ar/invoices/{id}/recognize-revenue` — Post `DR 1200 / CR 4100 + 2200` & create `Receivable`.
- `GET /ar/receivables` — List posted receivables.
- `GET /ar/receipts`, `POST /ar/receipts` — Record receipt / advance / multi-invoice allocation.
- `POST /ar/receipts/{id}/allocate` — Allocate unapplied cash to receivables.
- `POST /ar/receipts/{id}/reverse` — Reverse receipt & linked journal.
- `POST /ar/credit-notes` — Post AR credit note, debit note, or write-off.
- `GET /ar/aging`, `GET /reports/accounts-receivable`, `GET /reports/ar-gl-reconciliation`

## Banking & Reconciliation
- `GET /banking/accounts`, `POST /banking/accounts`
- `POST /banking/accounts/{id}/request-change`, `POST /banking/accounts/{id}/approve-change`
- `GET /banking/statements`, `POST /banking/statements/import`, `GET /banking/statements/{id}`
- `GET /reconciliation/lines`, `GET /reconciliation/matches/{id}`
- `POST /reconciliation/run` — Run deterministic matching + Hindsight precedent recall.
- `POST /reconciliation/matches` — Create manual 1:1 / 1:N / N:1 / partial / bank-fee match.
- `POST /reconciliation/matches/{id}/confirm` — Confirm match (`CONTROLLER`/`FINANCE_ADMIN` + MFA).
- `POST /reconciliation/matches/{id}/reject` — Reject suggestion & retain correction.
- `POST /reconciliation/matches/{id}/unmatch` — Unmatch & reverse adjustment journal if applicable.
- `GET /reconciliation/summary`, `GET /reports/bank-reconciliation`
