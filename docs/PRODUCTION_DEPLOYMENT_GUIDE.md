# Production Deployment Guide

## 1. Prerequisites
- Linux host with Docker Engine 24+ and Docker Compose v2.
- Domain name pointing to the host (`A`/`AAAA` DNS records) and TLS certificates placed at `./deploy/certs/fullchain.pem` and `./deploy/certs/privkey.pem` (e.g., provisioned via Certbot/Let's Encrypt).
- PostgreSQL 16 roles initialized via `backend/db/init/` (`ledgerloop_migrator` for migrations, non-superuser `ledgerloop_app` with `NOBYPASSRLS` for runtime).

## 2. Environment Configuration
1. Copy `.env.prod.example` to `.env.prod` (never commit `.env.prod` to Git).
2. Set strong, unique values for:
   - `POSTGRES_PASSWORD`, `DATABASE_URL`, `MIGRATION_DATABASE_URL`
   - `JWT_SECRET_KEY` (>= 48 random chars)
   - `MFA_ENCRYPTION_KEY` (valid Fernet key via `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`)
   - `CORS_ORIGINS` and `TRUSTED_HOSTS` (explicit production domain, no `*`)
   - `S3_ACCESS_KEY` / `S3_SECRET_KEY`
   - `HINDSIGHT_API_KEY`, `GROQ_API_KEY`, and optionally `RESEND_API_KEY` + verified `EMAIL_FROM`

## 3. Startup & Verification
```bash
docker compose -f compose.prod.yaml --env-file .env.prod config --quiet
docker compose -f compose.prod.yaml --env-file .env.prod up -d --build
```
Verify readiness and metrics via the Nginx gateway:
- `GET /api/v1/health/live` -> `{"status":"live"}`
- `GET /api/v1/health/ready` -> `{"status":"ready","database":"up","worker":"healthy"}`
- `GET /api/v1/metrics` -> Prometheus exposition format
