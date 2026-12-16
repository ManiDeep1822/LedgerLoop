# Enterprise demo audit — resumable task tracker

Started 2026-12-16. Branch `feat/enterprise-demo-data`, HEAD
`060a7bdd1e619cce5656e8736b105e4b3aa858f8`. RC2 remains `39103cb`.

| Task | Status | Evidence / next action |
|---|---|---|
| Read full handover; inspect Git and partial edits | Verified | Eight modified seed files, one untracked checkpoint, no staged changes; preserved |
| Inspect existing reports and checkpoint | Partial | Five demo reports are stale; checkpoint reports replacement demo and 4,879 journals |
| Docker/database connectivity and tenant identification | Verified | Docker 29.10.2; migration 0008_erp_h; app role non-superuser/NOBYPASSRLS; original demo archived, replacement exists |
| Root-cause accounting diagnosis | In progress | Compare both actual tenant-scoped ledgers; no financial mutations |
| Verified restorable backup and object/memory metadata | Not started | Required before data correction |
| Safe financial corrections and realistic transactions | Not started | Determine correction scope from evidence; no reseed authorized implicitly |
| Documents and public-data provenance | Not started | Validate objects and source totals; existing claims not accepted as proof |
| Live Hindsight retention/recall and isolation | Partial | Seeder uses nonexistent RetainResult.ok/memory_id; actual status needs checking |
| Populated UI and modules | Not started | Existing E2E claims are historical |
| Accounting integrity, isolated seed and regression | Not started | Inspect test fixtures before running |
| Final evidence reports and task reconciliation | Not started | Do not claim audit completion |

Runtime finding: worker container is unhealthy; investigate inherited HTTP healthcheck
versus actual heartbeat before restarting anything. No repository-local AGENTS.md
was found by recursive file search. No seed command has been run by Codex.

Read-only query attempt for `hindsight_memory_id` failed: the actual model has
`hindsight_document_id` and `hindsight_operation_id`. Transaction was read-only;
no data changed. Corrected evidence collector uses the actual schema.
