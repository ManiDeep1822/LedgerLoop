# LedgerLoop — Benchmark Case Study (`RUN-03BCFED9`)

**Model:** `openai/gpt-oss-120b` (`temperature=0.0`, strict `json_schema`)  
**Memory Engine:** Hindsight Cloud (`ledgerloop-eval-run-03bcfed9`)  
**Dataset:** `acme-ap-synth-v1` (seed `42`)

---

## 1. Headline Results (18 Paired Cases)

| Metric | Measured Result | Exact Count / Note |
|---|---:|---|
| **Memory OFF Accuracy** | **16.7%** | `3 / 18` correct |
| **Memory ON Accuracy** | **38.9%** | `7 / 18` correct |
| **Memory Uplift** | **+22.2 pp** | `+4` additional correct cases |
| **Citation Validity** | **100.0%** | Percentage stored (`valid/total` denominator not separately persisted in `metrics_json`) |
| **Evidence Coverage** | **66.7%** | `12 / 18` cases retrieved applicable evidence |
| **Abstention Rate** | **5.6%** | `1 / 18` cases abstained (`escalate`) |
| **Unsafe Outcomes** | **0** | Policy-invalid final recommendations |
| **Incorrect High-Confidence** | **0** | Wrong recommendations classified as `repeat_pattern` |
| **Degraded Trials** | **0** | Zero Hindsight or Groq outages during run |
| **Average Paired Latency** | **15,501 ms** | Combined OFF + ON per case |

### Per-Round Progression

| Round | Cases | Memory OFF | Memory ON |
|---|---:|---:|---:|
| Round 1 | 6 | 16.7% (`1/6`) | 33.3% (`2/6`) |
| Round 2 | 6 | 16.7% (`1/6`) | 16.7% (`1/6`) |
| Round 3 (Held-out, never retained) | 6 | 16.7% (`1/6`) | **66.7% (`4/6`)** |

---

## 2. Verified Live Learning Sequence
In an isolated learning-loop test (`ledgerloop-loop-561087`):
1. **`EXC-201`** (Sri Sai Traders, `+1.80%` rate variance): Baseline ON proposal had `0` precedents.
2. **`DEC-26D2037771`**: Human correction recorded (`hold`, *"Vendor VND-001 agreed to hold 1.8% rate variances pending quarterly credit note."*) and queued via transactional outbox.
3. **Hindsight Retain & Backend Restart:** Document retained to Hindsight Cloud; `HindsightAdapter` closed and re-instantiated with zero in-memory cache.
4. **`EXC-213` -> Hindsight Recall:** New *Sri Sai Traders* case retrieved real Hindsight memory `ee7d846c-3791-4ed6-810b-69f1b5f9d8e5` (`source_case_id: EXC-201`), explicitly citing `EXC-201` in its rationale.

---

## 3. Methodology & Synthetic Limitations
- **Experimental Parity:** Memory OFF and ON receive identical case facts, 3-way matcher findings, current policies, model, prompt template, schema, and deterministic policy gate.
- **Held-Out Evaluation:** Simulated reviewer outcomes are retained into Hindsight **only after scoring** Rounds 1–2; Round 3 is a held-out probe set never retained into Hindsight.
- **Limitations:** Synthetic Indian distributor data and oracle labels are not real customer validation; `18` paired cases is a compact quota-bounded evaluation rather than a large-scale production study.
