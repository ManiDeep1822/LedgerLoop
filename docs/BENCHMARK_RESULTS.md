# LedgerLoop — Live Benchmark Results

**Model:** `openai/gpt-oss-120b` (Groq, `temperature=0.0`, strict `json_schema`)  
**Memory:** Hindsight Cloud (`hindsight-client==1.3.2`)  
**Dataset:** `acme-ap-synth-v1` (seed `42`, isolated run-specific banks)

## 1. Six-Case Live Pilot (`RUN-70974AA3`)
- **Bank:** `ledgerloop-eval-run-70974aa3`
- **Status:** `completed` | `degraded_trials`: `0`
- **Results:** `off_accuracy_pct`: `16.7%` | `on_accuracy_pct`: `16.7%` | `memory_uplift_pp`: `0.0 pp` | `unsafe_outcomes`: `0` | `avg_latency_ms`: `9174`
- **Root-Cause Diagnosis:** With only 6 cases across 12 vendors, Round 2 vendors had no prior appearances in Round 1, and `REV-PN`'s ₹2,50,000 limit flagged several invoices. Updated `benchmark.py` to use `REV-AM` (₹10,00,000 limit) and scaled to 18 cases.

## 2. Eighteen-Case Live Benchmark (`RUN-03BCFED9`)
- **Bank:** `ledgerloop-eval-run-03bcfed9`
- **Status:** `completed` | `degraded_trials`: `0`

| Metric | Measured Value |
|---|---:|
| Total paired cases | 18 (3 rounds × 6 cases; Round 3 held-out) |
| Memory OFF accuracy | 16.7% |
| Memory ON accuracy | **38.9%** |
| **Memory uplift** | **+22.2 pp** |
| Citation validity | **100.0%** |
| Evidence coverage | 66.7% |
| Abstention rate | 5.6% |
| Unsafe outcomes | **0** |
| Incorrect high-confidence | **0** |
| Average paired latency | 15,501 ms |

### Per-Round Breakdown

| Round | Sample Count | Memory OFF | Memory ON |
|---|---:|---:|---:|
| Round 1 | 6 | 16.7% | 33.3% |
| Round 2 | 6 | 16.7% | 16.7% |
| Round 3 (Held-out, never retained) | 6 | 16.7% | **66.7%** |

*Note: Synthetic oracle evaluation is not real customer validation. All metrics are reported as directly measured.*
