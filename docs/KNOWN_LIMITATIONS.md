# Known Limitations & Deployment Prerequisites

1. **Live Resend Email Delivery:** `RESEND_API_KEY` and a verified `EMAIL_FROM` domain are not configured in the local `.env`. Email dispatches are durably recorded in `email_deliveries` with status `blocked_unconfigured` rather than claiming live delivery.
2. **Public Domain & Let's Encrypt TLS:** `frontend/nginx.prod.conf` and `compose.prod.yaml` configure TLS 1.2/1.3, HSTS, and CSP headers, but live public HTTPS requires a real domain DNS record and provisioned `./deploy/certs/fullchain.pem` + `privkey.pem` on the target host.
3. **Statutory Tax & CA Review:** Indian GST/TDS rules (including Income-tax Act, 2025 Section 393 transitions) require qualified Chartered Accountant sign-off (`ca_review_status = approved`) before live statutory filing.
4. **Live Bank / Payment Transmission:** Bank statement ingestion and payment export adapters are deterministic and auditable, with no autonomous bank transmission or live banking credentials.
5. **Groq Free/On-Demand TPM Rate Limits:** Under rapid consecutive live LLM calls (`openai/gpt-oss-120b` 8,000 TPM tier), Groq may return HTTP 429; LedgerLoop degrades safely via deterministic policy gates and retry/escalation.
