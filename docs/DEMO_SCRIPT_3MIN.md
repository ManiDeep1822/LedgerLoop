# LedgerLoop — 3-Minute Live Demo Script

**Pre-Demo Check:** Ensure `.env` has live Hindsight & Groq keys, `.\scripts\dev.ps1` is running, and `http://localhost:5173/exceptions` shows `Hindsight: configured` and `Model: configured` in the sidebar.

---

## 0:00–0:30 — Operational Queue (`/exceptions`)
- Open `http://localhost:5173/exceptions`.
- Highlight the Linear/Stripe-inspired financial table: Indian INR `tabular-nums`, deterministic `Variance` column, priority/status badges, and URL-synced filters.
- Click **`EXC-201`** (*Sri Sai Traders*, `+1.80%` rate variance).

## 0:30–1:15 — Deterministic Comparison & Memory OFF vs ON (`/exceptions/EXC-201`)
- Walk through the **Three-way invoice comparison** (PO vs Invoice vs GRN), **Deterministic findings**, and **Policy & deterministic safety checks** (`POL-2026-Q4`).
- Toggle Memory **`OFF`** -> click **Generate recommendation**. Point out that OFF relies only on current policy and facts.
- Toggle Memory **`ON`** -> click **Generate recommendation**. Expand the retrieved Hindsight precedent to show the real `memory_id`, `source_case_id`, date, and policy version.

## 1:15–2:00 — Human Correction & Transactional Outbox (`EXC-201 -> DEC-26D2037771 -> Hindsight Retain`)
- Click **Correct**, choose an action (e.g., `Hold` or `Recommend approval`), enter a clear vendor reason, and click **Save & retain**.
- Show the **Memory sync** card transitioning (`pending` -> `processing` -> `synchronized`) and open **Activity** (`/activity`) to show the immutable audit trail.

## 2:00–2:30 — New-Case Recall (`EXC-213`) & Policy Override (`EXC-204`)
- Open a second *Sri Sai Traders* case (`EXC-213`) and generate a Memory `ON` recommendation to prove the newly retained correction is recalled from Hindsight with a valid citation.
- Open **`EXC-204`** (*Nizamabad Unverified Traders*) to demonstrate that the deterministic policy gate blocks `recommend_approve` for unregistered vendors regardless of history.

## 2:30–3:00 — Fair Evaluation (`/learning-lab`)
- Open **Learning Lab** (`/learning-lab`) and present the measured 18-case benchmark (`RUN-03BCFED9`): Memory OFF `16.7%` (`3/18`) vs. Memory ON `38.9%` (`7/18`), **+22.2 pp** uplift, **100%** citation validity, and **0** unsafe outcomes, noting synthetic-data scope.

---

## API Failure Recovery Procedure
- **If Groq or Hindsight times out live:** Point out the honest `degraded` / `model_fallback_escalation` banner (the system never fabricates memories or answers). Retry once, or switch to the pre-recorded backup video if venue Wi-Fi drops.
- **Never** present cached or mocked responses as live API results.
