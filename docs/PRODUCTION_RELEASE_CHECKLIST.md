# Production Release Checklist (`v2.0.0-erp-rc1`)

- [x] Hackathon `main` (`c161629`) and tag `v1.0.0-hackathon` preserved untouched
- [x] ERP-G Step 0 closed (`304e4aa`) with live 6-case held-out Memory ON vs OFF evaluation (`RUN-FE1F9065`)
- [x] Production config fail-closed validation implemented and tested (`test_production_config_fails_closed`)
- [x] MFA encryption key rotation (`MultiFernet` + `PREVIOUS_MFA_ENCRYPTION_KEYS`) implemented and tested
- [x] PostgreSQL-backed distributed rate limiting (`0008_erp_h`) wired and verified across workers
- [x] Resend transactional email outbox (`email_deliveries`) implemented (fails closed to `blocked_unconfigured` when unconfigured)
- [x] Health (`/health/live`, `/health/ready`), `/metrics`, and `/operations/integrity-check` verified
- [x] `compose.prod.yaml`, `frontend/nginx.prod.conf`, `.env.prod.example`, and `.github/workflows/ci.yml` validated
- [x] PostgreSQL `pg_dump` + isolated restore drill completed (3.60s, 0 errors)
- [x] Concurrent load test completed against Docker stack (120 requests, 64.47 RPS, p95 304.7 ms, 0 errors)
- [x] Backend `ruff check .` (0 errors) and `pytest -v` (**64 passed, 0 failed, 0 skipped**)
- [x] Frontend `npm run lint`, `vitest` (**3 passed**), `npm run build`, and Playwright E2E (**6 passed**)
- [x] Zero secrets tracked in Git (`git ls-files`)
