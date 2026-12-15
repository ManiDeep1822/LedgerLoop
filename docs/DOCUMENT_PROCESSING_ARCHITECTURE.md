# LedgerLoop ERP-B Document Processing Architecture

## Pipeline Stages

```
Upload (multipart/form-data)
  │
  ▼
[1] Size & Magic-Byte Validation (PDF / PNG / JPEG / CSV, max 15 MB)
  │  (Client MIME types & paths ignored; SHA-256 computed)
  ▼
[2] Private S3/MinIO Storage (orgs/{org_id}/documents/{doc_id}/v{ver}/{sha256[:16]})
  │  + Document, DocumentVersion, DocumentJob (status=pending) persisted in PostgreSQL
  ▼
[3] Durable Worker Claim (FOR UPDATE SKIP LOCKED + 60s lease_expires_at recovery)
  │
  ▼
[4] ClamAV Malware Scan (TCP INSTREAM + deterministic EICAR check)
  ├── FOUND ──► scan_status=quarantined, pipeline_status=quarantined (content & verify blocked)
  └── OK    ──► scan_status=clean
                  │
                  ▼
[5] Extraction & Field Validation
  ├── CSV         ──► csv.DictReader deterministic parser
  ├── Text PDF    ──► pdfplumber text & table extraction
  └── Scanned PDF / PNG / JPEG ──► pdf2image + Tesseract OCR (real word confidence mean)
                  │
                  ▼
[6] Awaiting Human Verification (/inbox/documents/:id)
  │  (Missing fields flagged; never fabricated; no unverified OCR retained in Hindsight)
  ▼
[7] Human Confirmation (POST /documents/{id}/verify)
  │  ──► Creates Invoice + InvoiceItems ──► Three-Way Matching (matcher.py) ──► ExceptionCase if discrepancies
```

## Security & Isolation Guarantees
- **No Public Bucket:** MinIO/S3 bucket `ledgerloop-docs` is private; content is served only via authenticated, RLS-scoped `GET /api/v1/documents/{id}/content` with `X-Content-Type-Options: nosniff`.
- **Quarantine Enforcement:** Quarantined documents return `403` on content download and `409` on invoice verification or retry.
- **Worker Tenant Isolation:** `app.workers.document_worker` iterates global `organizations` and sets `SELECT set_config('app.current_org_id', :org_id, true)` before claiming and processing each tenant's `DocumentJob`.
- **AI/PII Boundary:** Vendor PAN, bank account details, and raw uploaded documents are never forwarded to Groq or Hindsight.
