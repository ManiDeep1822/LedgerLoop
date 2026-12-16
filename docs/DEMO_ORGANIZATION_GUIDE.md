# Demonstration Organization Guide

## 1. Organizations Created
1. **Primary:** `Acme Distribution Pvt. Ltd. — DEMO` (`org-demo-acme-distribution-`, slug `acme-distribution-demo`)
   - **Headquarters:** Hyderabad, Telangana | **Branches:** Hyderabad, Bengaluru, Vijayawada, Pune
   - **Currency:** INR | **Fiscal Year:** `FY 2026-27` (`2026-04-01` to `2027-03-31`)
2. **Secondary (Isolation Verification):** `Horizon Packaging & Trading Co. — DEMO` (`org-demo-horizon-pkg`)

## 2. Team Roster (`@acme-demo.example.com`)
- `ananya.rao@acme-demo.example.com` (`FINANCE_ADMIN`), `vikram.menon@acme-demo.example.com` (`FINANCE_ADMIN`)
- `priya.nair@acme-demo.example.com`, `rohan.kulkarni@acme-demo.example.com`, `meera.iyer@acme-demo.example.com` (`APPROVER`)
- `karthik.reddy@acme-demo.example.com`, `sneha.patel@acme-demo.example.com`, `arjun.desai@acme-demo.example.com`, `divya.sharma@acme-demo.example.com` (`AP_CLERK`)
- `siddharth.verma@acme-demo.example.com`, `kavya.joshi@acme-demo.example.com`, `nikhil.bose@acme-demo.example.com` (`VIEWER`)

## 3. Secure Access & Re-Seeding Commands (PowerShell)
No passwords are committed to Git. Set `$env:DEMO_USER_PASSWORD` at runtime before seeding:
```powershell
cd "D:\HackwithHyderabad 4.0\backend"
$env:DATABASE_URL = "postgresql+psycopg://ledgerloop_app:app_dev_password@127.0.0.1:55432/ledgerloop_erp"
$env:S3_ENDPOINT_URL = "http://127.0.0.1:9000"
$env:DEMO_USER_PASSWORD = "<YOUR_LOCAL_DEMO_PASSWORD>"

# Dry-run preview
uv run python scripts/seed_enterprise_demo.py --size standard --dry-run

# Idempotent population / resume
uv run python -u scripts/seed_enterprise_demo.py --size standard --org-slug acme-distribution-demo --confirm --with-external-ai
```
Optional 60-case held-out Hindsight evaluation (consumes Groq TPM quota):
```powershell
uv run python -u scripts/seed_enterprise_demo.py --size standard --org-slug acme-distribution-demo --confirm --with-external-ai --run-eval
```
