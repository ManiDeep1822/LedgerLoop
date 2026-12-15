# LedgerLoop — Hackathon Release Checklist

## Verified Technical Readiness
- [x] `.env` excluded from Git (`.gitignore`) and loaded cleanly
- [x] Live Hindsight Cloud `create_bank`, `retain`, `recall`, `reflect`, and isolation verified
- [x] Live Groq `openai/gpt-oss-120b` strict JSON-schema recommendations verified
- [x] End-to-end learning loop + restart persistence verified (`EXC-201` -> `DEC-26D2037771` -> `EXC-213`)
- [x] Live 18-case fair benchmark executed (`+22.2 pp` uplift, `100%` citation validity, `0` unsafe outcomes)
- [x] Backend lint (`ruff`) & tests (`pytest`: 22 passed)
- [x] Frontend lint (`eslint`), unit tests (`vitest`: 3 passed), TypeScript build (`tsc -b && vite build`), and Playwright E2E passed
- [x] `compose.yaml` syntax validated (`docker compose config --quiet`)

## Remaining Team / Submission Actions
- [ ] Capture genuine **Band AI Desktop** usage screenshots/evidence
- [ ] Complete required team member content deliverables (articles, social posts, videos)
- [ ] Record backup demo video for unreliable venue Wi-Fi
