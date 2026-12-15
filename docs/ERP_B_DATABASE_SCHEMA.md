# LedgerLoop ERP-B Database Schema (`0002_erp_b`)

Migration: `backend/alembic/versions/0002_erp_b_master_data_documents.py` (`down_revision = "0001_erp_a"`).

## 1. Extended Tenant-Owned Tables

| Table | Added Columns | Constraints / Notes |
|---|---|---|
| `vendors` | `vendor_code`, `legal_name`, `trading_name`, `gstin`, `pan_encrypted`, `pan_masked`, `registered_address`, `billing_address`, `contact_name`, `contact_email`, `contact_phone`, `currency`, `msme_category`, `msme_verified`, `bank_account_encrypted`, `bank_account_masked`, `bank_ifsc`, `bank_beneficiary_name`, `archived_at`, `created_at`, `updated_at` | `uq_vendors_org_code (org_id, vendor_code)`; PAN & bank account encrypted via Fernet and masked on read; hard deletion blocked when referenced. |
| `purchase_orders` | `po_number`, `status`, `discount_paise`, `tax_paise`, `expected_delivery_date`, `notes`, `revision_number`, `issued_at`, `issued_by_user_id`, `document_id`, `updated_at` | `uq_po_org_number (org_id, po_number)`; integer minor units (`paise`); immutable once `status != 'draft'`. |
| `po_items` | `uom`, `received_qty`, `discount_paise`, `tax_bps` | Composite FK `fk_po_items_org_po (org_id, po_id)`. |
| `goods_receipt_notes` | `grn_number`, `delivery_ref`, `warehouse_location`, `verification_status`, `document_id`, `notes`, `created_at` | `uq_grn_org_number (org_id, grn_number)`; composite FK `fk_grn_org_po`. |
| `grn_items` | `rejected_qty` | Composite FK `fk_grn_items_org_grn`. |
| `invoices` | `currency`, `discount_paise`, `source_type`, `document_id`, `extraction_status`, `verification_status`, `revision_of_invoice_id`, `note_type`, `created_at` | Composite FK `fk_invoices_org_vendor`; supports `standard`, `credit_note`, `debit_note`, and revisions. |
| `audit_events` | `case_id` nullable, `entity_type`, `entity_id` | Supports both `ExceptionCase` audit trails (`case_id`) and ERP-B entity audit trails (`entity_type`, `entity_id`). |

## 2. New Tenant-Owned Tables (All with `FORCE ROW LEVEL SECURITY`)

1. **`vendor_bank_change_requests`** — Staged bank-account change workflow with `fk_vbcr_org_vendor (org_id, vendor_id)`, `requested_by_user_id`, `reviewed_by_user_id`, `status` (`pending_approval` | `approved` | `rejected`).
2. **`documents`** — Private object metadata (`storage_bucket`, `storage_key`, `sha256_hash`, `scan_status`, `pipeline_status`, `extraction_method`, `extraction_confidence`, `extracted_json`, `validation_findings_json`), `uq_documents_org_id (org_id, id)`.
3. **`document_versions`** — Immutable version history with `fk_docver_org_doc (org_id, document_id)`.
4. **`document_jobs`** — Durable PostgreSQL job queue (`status`, `attempts`, `max_attempts`, `lease_owner`, `lease_expires_at`, `idempotency_key`), `uq_docjob_org_idem`, `fk_docjob_org_doc`.

All 20 tenant-owned tables in `public` enforce `ENABLE ROW LEVEL SECURITY`, `FORCE ROW LEVEL SECURITY`, fail-closed `app.current_org_id` policies, and `GRANT SELECT, INSERT, UPDATE, DELETE` to `ledgerloop_app` (`NOBYPASSRLS`).
