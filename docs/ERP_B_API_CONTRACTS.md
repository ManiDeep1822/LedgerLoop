# LedgerLoop ERP-B API Contracts

All endpoints require authenticated `HttpOnly` session cookies (`ll_access_token`) and `X-CSRF-Token` on mutating requests (`POST`, `PATCH`, `DELETE`). All queries and writes execute inside `get_tenant_session` (`SELECT set_config('app.current_org_id', :org_id, true)`).

## 1. Vendors (`/api/v1/vendors`)
- `GET /vendors?q=&status=active|archived|all&msme_category=&page=1&page_size=20` — Paginated vendor directory returning masked `pan_masked` and `bank_account_masked` only.
- `POST /vendors` (`WRITE_ROLES`, `201`) — Creates vendor; encrypts `pan` and `bank_account_number` at rest.
- `GET /vendors/{vendor_id}` — Returns vendor profile, `bank_change_requests`, `documents`, and `audit_events`.
- `PATCH /vendors/{vendor_id}` (`WRITE_ROLES`) — Updates non-bank vendor fields.
- `POST /vendors/{vendor_id}/archive` & `POST /vendors/{vendor_id}/activate` (`AP_LEAD`, `CONTROLLER`, `FINANCE_ADMIN`).
- `DELETE /vendors/{vendor_id}` — Blocked (`409` if referenced, `405` otherwise) to preserve audit integrity.
- `POST /vendors/{vendor_id}/bank-change-requests` (`WRITE_ROLES`, `201`) — Stages bank-account change without modifying active payment details.
- `POST /vendors/{vendor_id}/bank-change-requests/{req_id}/review` (`CONTROLLER`, `FINANCE_ADMIN`) — Approves/rejects staged bank change; enforces maker-checker (`requested_by_user_id != auth.user_id`).

## 2. Procurement (`/api/v1/procurement`)
- `GET /procurement/purchase-orders?status=&q=&page=1&page_size=20`
- `POST /procurement/purchase-orders` (`WRITE_ROLES`, `201`) — Creates `draft` or `issued` PO with deterministic `paise` totals.
- `GET /procurement/purchase-orders/{po_id}` — PO detail, line items, GRNs, documents, and audit trail.
- `PATCH /procurement/purchase-orders/{po_id}` (`WRITE_ROLES`) — Allowed only when `status == 'draft'` (`409 PO_IMMUTABLE` otherwise).
- `POST /procurement/purchase-orders/{po_id}/issue` & `/cancel` (`AP_LEAD`, `CONTROLLER`, `FINANCE_ADMIN`).
- `GET /procurement/goods-receipts?po_id=`
- `POST /procurement/goods-receipts` (`WRITE_ROLES`, `201`) — Uses `SELECT ... FOR UPDATE` on PostgreSQL to prevent concurrent over-receipt (`409 OVER_RECEIPT`) and updates PO status (`partially_received` / `received`).

## 3. Invoices (`/api/v1/invoices`)
- `GET /invoices?source_type=&q=&page=1&page_size=20`
- `POST /invoices` (`WRITE_ROLES`, `201`) — Manual invoice creation (`standard` | `credit_note` | `debit_note`, optional `revision_of_invoice_id`) + automatic three-way matching via `match_invoice_three_way`.
- `GET /invoices/{invoice_id}` — Invoice header, line items, and linked `ExceptionCase` (if any).
- `POST /invoices/{invoice_id}/match` (`WRITE_ROLES`) — Re-runs three-way matching.

## 4. Documents & Extraction Verification (`/api/v1/documents`)
- `GET /documents?pipeline_status=&entity_type=&page=1&page_size=20`
- `POST /documents/upload` (`WRITE_ROLES`, `201`, `multipart/form-data`) — Enforces `MAX_UPLOAD_BYTES` (15 MB) and magic-byte validation (`PDF`, `PNG`, `JPEG`, `CSV`), computes SHA-256, stores in private S3/MinIO bucket under `orgs/{org_id}/documents/{doc_id}/v{ver}/{sha256[:16]}`, flags `duplicate_of`, and runs/enqueues `DocumentJob`.
- `GET /documents/{doc_id}` — Returns metadata, `extracted_json`, `validation_findings_json`, `versions`, and `jobs`.
- `GET /documents/{doc_id}/content` — Streams authorized document bytes (`403` if quarantined, `404` across tenants).
- `POST /documents/{doc_id}/verify` (`WRITE_ROLES`) — Requires human confirmation of extracted fields; rejects `quarantined` documents (`409`); creates verified `Invoice` + `InvoiceItem` rows and runs `match_invoice_three_way`.
- `POST /documents/{doc_id}/retry` (`WRITE_ROLES`) — Retries failed extraction jobs (blocked for quarantined files).
