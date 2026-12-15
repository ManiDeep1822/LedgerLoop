# LedgerLoop — Judges Pitch

**Track:** Hack with Hyderabad 4.0 · Operations & Support · Accounts Payable Agent  
**One-Line Thesis:** LedgerLoop turns verified invoice-exception resolutions into retrievable institutional experience with **Hindsight Cloud**, making subsequent AP recommendations more useful, evidence-gated, and auditable without delegating payment authority to AI.

---

## The Problem
Accounts payable (AP) teams at growing distributors like **Acme Distribution** spend hours re-investigating recurring invoice exceptions—minor vendor rate variances, missing goods receipt notes (GRNs), unplanned freight charges, and suspected duplicates. The institutional knowledge of *why* a past discrepancy was approved, held, or escalated is scattered across emails and individual employees.

## The Solution: LedgerLoop
LedgerLoop is an enterprise AP decision-support workspace (never a bank or payment executor) combining:
1. **Deterministic 3-Way Matcher:** Compares Invoice, PO, and GRN at line and header levels using integer-paise arithmetic.
2. **Hindsight Cloud Memory:** Retains verified human resolutions (via a transactional SQLite outbox) and retrieves dated, vendor-scoped precedents on future cases.
3. **Structured Advisory Agent (`openai/gpt-oss-120b`):** Generates strict JSON-schema recommendations with validated Hindsight `memory_id` citations.
4. **Deterministic Policy Gate:** Enforces current policy limits, GRN rules, and vendor registration status—current policy **always** overrides historical precedent.

## Proven Learning & Measured Impact
- **Verified Live Learning Loop:** `EXC-201` (baseline `0` precedents) -> Human Correction `DEC-26D2037771` -> Hindsight Retain -> Backend Restart -> `EXC-213` recalled real Hindsight memory `ee7d846c-3791-4ed6-810b-69f1b5f9d8e5` citing `EXC-201`.
- **18-Case Fair Benchmark (`RUN-03BCFED9`):**
  - Memory OFF: **16.7%** (`3/18`)
  - Memory ON: **38.9%** (`7/18`) — **+22.2 percentage points** uplift
  - Held-out Round 3: **16.7%** (`1/6`) -> **66.7%** (`4/6`)
  - Citation Validity: **100.0%** | Unsafe Outcomes: **0** | Degraded Trials: **0**
