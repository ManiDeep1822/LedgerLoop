# LedgerLoop — Judge Demonstration Scripts

## 3-Minute Live Demo Script
1. **Exception Queue (`/exceptions`):** Point out Acme Distribution's operational AP queue with INR amounts, variance %, priority, and status filters. Click `EXC-201` (*Sri Sai Traders*, +1.80% rate variance).
2. **Case Review (`/exceptions/EXC-201`):** Show the 3-way Invoice/PO/GRN comparison table, deterministic findings, and active policy (`POL-2026-Q4`).
3. **Memory OFF vs ON:** Toggle Memory `OFF` and click **Generate recommendation**; then toggle Memory `ON` and generate again. Expand the retrieved Hindsight precedent to show the real `memory_id`, `source_case_id`, date, and policy version.
4. **Human Correction & Outbox Sync:** Click **Correct**, choose an action, enter a reason, and click **Save & retain**. Show the `Memory sync` card and open `/activity` to show the audit trail.
5. **New-Case Recall & Policy Override:** Open a second *Sri Sai Traders* case to show Hindsight recall of the correction. Then open `EXC-204` (*Nizamabad Unverified Traders*) to demonstrate that current policy overrides history and blocks approval.
6. **Learning Lab (`/learning-lab`):** Present the measured ON vs. OFF accuracy (`38.9%` vs `16.7%`, `+22.2 pp`), `100%` citation validity, and `0` unsafe outcomes, noting synthetic-data scope.

## 60-Second Backup Script
1. Open `EXC-201` -> show 3-way comparison and deterministic findings.
2. Compare `OFF` vs `ON` proposal and expand the dated Hindsight precedent.
3. Show `EXC-204` policy-gate override.
4. Show Learning Lab measured results (`+22.2 pp` uplift, `0` unsafe outcomes).
