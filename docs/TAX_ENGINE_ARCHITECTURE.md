# LedgerLoop ERP-D — Versioned Indian Tax Engine Architecture

## Design Principles

1. **Effective-Date Versioning:** Every GST and TDS rule belongs to a `TaxRegime` (`gst_2017`, `it_act_1961`, `it_act_2025`), `TaxCategory`, and `RegulatorySource`, and is governed by `effective_from` / `effective_to` dates.
2. **Rule Immutability:** Activated `tax_rule_versions` are protected by PostgreSQL trigger `trg_tax_rule_immutability`, preventing edits or deletions once active (permitting only `active -> superseded`).
3. **Trigger-Event Regime Selection (TDS):** TDS regime and rule selection uses `min(credit_date, payment_date)` — never invoice date alone — cleanly enforcing the April 1, 2026 transition from the Income-tax Act, 1961 to Section 393 of the Income-tax Act, 2025.
4. **Zero Floating-Point Math:** All bases, thresholds, and tax components use integer `paise` (`BigInteger`), basis points (`bps`), and `Decimal(..., ROUND_HALF_UP)`.
5. **Fail-Safe Specialist Review:** Missing GSTINs, invalid state codes, missing HSN/SAC schedules, or non-resident Section 195/393(2) DTAA cases mark the calculation `unsupported` instead of inventing tax amounts.
6. **Concurrency & Idempotency:** Vendor-level `SELECT ... FOR UPDATE` serializes cumulative FY threshold calculations, and unique `(org_id, idempotency_key)` prevents duplicate `TaxLiability` and `TDSDeduction` records.
7. **AI Safety Boundary:** Hindsight memory and Groq LLM remain strictly advisory and cannot override statutory rules or post tax journals.
