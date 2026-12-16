# Security Audit Report (ERP-H)

## 1. Authentication, Session & Tenant Isolation
- **Password Hashing:** Argon2id (`argon2-cffi`).
- **Tokens & Cookies:** Short-lived JWT access tokens + rotating refresh-token families with reuse detection stored exclusively in `HttpOnly` cookies (never `localStorage`/`sessionStorage`), paired with `X-CSRF-Token` double-submit validation.
- **MFA & Key Rotation:** TOTP MFA enforced for privileged financial roles (`FINANCE_ADMIN`); TOTP secrets encrypted with Fernet and supporting zero-downtime key rotation via `PREVIOUS_MFA_ENCRYPTION_KEYS` (`MultiFernet`).
- **PostgreSQL RLS:** Fail-closed `tenant_isolation_policy` (`USING` + `WITH CHECK` requiring non-empty `app.current_org_id`) enforced via `FORCE ROW LEVEL SECURITY` under restricted role `ledgerloop_app` (`rolsuper=false`, `rolbypassrls=false`).

## 2. Network, Proxy & Abuse Protection
- **Production Fail-Closed Config:** `validate_production_settings` blocks startup if `JWT_SECRET_KEY` is weak, `COOKIE_SECURE=false`, `DEMO_RESET_ENABLED=true`, `CORS_ORIGINS`/`TRUSTED_HOSTS` contain `*`, or `DATABASE_URL` uses SQLite.
- **Nginx Security Headers (`frontend/nginx.prod.conf`):** TLS 1.2/1.3, HSTS (`max-age=31536000; includeSubDomains`), strict CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `client_max_body_size 20m`.
- **Distributed Rate Limiting:** PostgreSQL-backed `rate_limit_buckets` enforces shared limits across backend workers for `/auth/login`, `/auth/register-org`, `/auth/password-reset/request`, `/auth/mfa/verify`, `/orgs/invitations/accept`, `/intelligence/assistant/ask`, `/documents/upload`, and CSV report exports.

## 3. Secrets & Log Redaction
- `git ls-files` confirmed zero tracked `.env`, `.pem`, or `.key` files.
- `app/core/logging.py` redacts `Bearer` tokens, `gsk_*`, `re_*`, PostgreSQL connection passwords, and secret/key assignments from application logs.
- `test_erp_h_hardening.py` verified fail-closed config, key rotation, log redaction, and multi-worker rate limiting.
