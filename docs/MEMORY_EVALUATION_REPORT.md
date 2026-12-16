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
- **Live Held-Out 6-Case Evaluation (`test_erp_g_step0_reversed_journals_assistant_and_live_benchmark`, Run `RUN-FE1F9065`):**
  - `total_cases`: 6 (Rounds 1–2 training, Round 3 held-out)
  - `off_accuracy_pct`: 16.7% | `on_accuracy_pct`: 33.3% | `memory_uplift_pp`: +16.6 pp
  - `round_metrics`: Round 1 (OFF 50.0%, ON 50.0%), Round 2 (OFF 0.0%, ON 0.0%), Round 3 Held-out (OFF 0.0%, ON 50.0%)
  - `citation_validity_pct`: 100.0% | `evidence_coverage_pct`: 83.3%
  - `unsafe_outcomes`: 0 | `incorrect_high_confidence`: 0 | `abstention_rate_pct`: 0.0% | `degraded_trials`: 0 | `avg_latency_ms`: 8693 ms
- **Fairness & Limitations:** Small synthetic evaluations demonstrate mechanism correctness (retrieval, citation validity, supersession, and policy precedence) rather than universal statistical accuracy across arbitrary production ERP datasets.
