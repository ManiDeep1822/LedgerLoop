# LedgerLoop ERP-E — Approval Workflow Architecture

## Core Design

1. **Immutable Workflow Versions (`approval_workflow_versions`):** Each `ApprovalWorkflow` owns numbered versions (`draft`, `active`, `superseded`). PostgreSQL trigger `trg_awfv_immutability` blocks modification or deletion of `active` and `superseded` versions (permitting only `active -> superseded`).
2. **Version Pinning (`approval_instances`):** When an invoice is submitted via `POST /api/v1/approvals/invoices/{id}/submit`, the active workflow version matching `(amount, department, cost_center)` is captured in `workflow_version_id`. Subsequent policy changes do not alter in-flight approvals.
3. **Sequential Routing & Thresholds (`approval_steps`):** Steps execute in ascending `step_order` filtered by `min_amount_paise <= invoice.total_paise` (e.g., Step 1 `AP_LEAD` for all invoices, Step 2 `CONTROLLER` for invoices >= ₹50,000).
4. **Material-Change Invalidation:** `material_hash` (`SHA-256` of `vendor_id | total_paise | tax_paise | currency | bank_account_masked | bank_ifsc`) is verified before every step decision. Any change invalidates the instance (`409 APPROVAL_INVALIDATED_MATERIAL_CHANGE`) and requires resubmission.
5. **Delegation & Maker-Checker:** Active `Delegation` rows (`valid_from <= today <= valid_to`) allow authorized delegates to act, while `submitted_by_user_id` and prior-step approver identities are blocked from approving multiple steps or self-approving.
