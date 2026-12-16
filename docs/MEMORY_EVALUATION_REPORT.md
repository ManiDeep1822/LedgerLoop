# Memory Evaluation & Fair Learning Lab Report (ERP-G)

## 1. Experimental Parity
The Learning Lab (`backend/app/services/benchmark.py` and `tests/test_phase9_audit.py`) evaluates **Memory ON** vs **Memory OFF** using identical:
- Model (`groq_model`), temperature (`0.0`), and prompt structure (differing only in retrieved historical precedent availability).
- Deterministic business rules, policy gate (`policy_gate.py`), and safety constraints.
- Held-out evaluation cases (never retained as training answers).

## 2. Live Verification Evidence (ERP-F & ERP-G)
- **Live Two-Tenant Hindsight Isolation (`test_live_hindsight_two_bank_tenant_isolation`):** Verified against Hindsight Cloud that Tenant A and Tenant B banks remain strictly isolated.
- **Live Reconciliation Learning (`test_erp_f_step0_concurrent_receipt_auth_and_live_hindsight_recon`):** Verified live `retain_resolution` + tag-scoped `recall_for_exception` (`vendor:bank_recon`) on a synthetic bank fee correction.
- **Live Memory Lifecycle & Supersession (`test_erp_g_hindsight_memory_precedence_assistant_and_anomalies`):** Verified `MemoryEvent` retention -> supersession with replacement -> `evaluate_policy_precedence` excluding superseded/stale precedents -> read-only Financial Assistant citing deterministic reports and `hindsight_memory_ids` -> prompt-injection resistance.
- **Fairness & Limitations:** Small synthetic evaluations demonstrate mechanism correctness (retrieval, citation validity, supersession, and policy precedence) rather than universal statistical accuracy across arbitrary production ERP datasets.
