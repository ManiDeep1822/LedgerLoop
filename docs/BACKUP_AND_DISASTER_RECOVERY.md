# Backup & Disaster Recovery Plan

## 1. Backup Strategy
- **PostgreSQL 16:** Automated daily `pg_dump -Fc` logical backups plus WAL archiving in managed production environments.
- **Object Storage (MinIO / S3):** Bucket versioning enabled on `ledgerloop-docs` with cross-region replication in production.
- **Hindsight Memory:** Institutional memory lives in Hindsight Cloud banks mapped per organization via `memory_bank_mappings`; outbox rows in PostgreSQL allow idempotent replay if needed.

## 2. Verified Restore Drill Evidence
Executed against the live Docker PostgreSQL 16 instance (`ledgerloop_erp`):
1. `pg_dump -U postgres -d ledgerloop_erp -Fc -f /tmp/ledgerloop_drill.dump`
2. Created isolated database `ledgerloop_restore_drill` and executed `pg_restore --no-owner --no-privileges`.
3. Verified restored counts: `868` organizations, `232` journals, `39` payables, `23` receivables, `6` memory events.
4. Dropped temporary `ledgerloop_restore_drill` and removed `/tmp/ledgerloop_drill.dump`.
- **Measured Total Drill Duration:** **3.60 seconds** (RTO < 5 minutes for current dataset scale).

## 3. Key Rotation Procedure
1. Generate a new Fernet key (`MFA_ENCRYPTION_KEY`) and move the prior key to `PREVIOUS_MFA_ENCRYPTION_KEYS` (comma-separated).
2. Restart backend services; existing MFA secrets continue decrypting seamlessly via `MultiFernet`.
3. Run a maintenance script calling `rotate_mfa_ciphertext` on `users.mfa_secret_enc`, then remove the retired key from `PREVIOUS_MFA_ENCRYPTION_KEYS`.
