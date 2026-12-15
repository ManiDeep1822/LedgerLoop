# LedgerLoop — Judges Q&A

**Q1: Why use Hindsight Cloud instead of a standard SQL query or vector DB?**  
SQLite stores the authoritative current state (amounts, policies, decisions), while Hindsight extracts structured experiences, links entities across cases, and runs TEMPR multi-strategy retrieval (semantic + keyword + graph + temporal). We explicitly separate SQLite outbox records from Hindsight recall in the Memory Explorer so there is no confusion.

**Q2: Can the AI agent approve or execute a payment?**  
No. LedgerLoop has zero payment execution tools. Every action (`recommend_approve`, `hold`, `request_information`, etc.) is strictly advisory and requires human review.

**Q3: What happens if historical memory conflicts with current policy?**  
Current policy always wins. `apply_policy_gate` in `backend/app/services/policy_gate.py` deterministically overrides `recommend_approve` if a vendor is unregistered, GRN is missing when required, reviewer authorization limits are exceeded, or a tax/duplicate flag is present.

**Q4: How do you prevent LLM citation hallucinations?**  
`resolver.py` validates every `cited_memory_id` returned by `openai/gpt-oss-120b` against the exact set of `memory_id`s returned by Hindsight in that request, stripping any unknown ID and flagging `unknown_citation_stripped`.

**Q5: How do you know your benchmark uplift (+22.2 pp) is fair?**  
Memory OFF and ON use identical case facts, 3-way matcher output, current policy, model (`openai/gpt-oss-120b`), `temperature=0.0`, prompt template, JSON schema, and policy gate. Memory OFF is never forced to escalate. The evaluation bank starts empty, simulated feedback is retained only *after* scoring, and Round 3 is a held-out probe set never retained into Hindsight.
