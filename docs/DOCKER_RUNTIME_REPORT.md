# LedgerLoop — Docker Runtime Validation Report

**Date:** 16 December 2026  
**Docker Engine:** `29.10.1` (`linux/amd64`, Docker Desktop `4.102.0`)  
**Docker Compose:** `v5.8.1`

---

## 1. Container Architecture
- **`backend` (`python:3.11.11-slim`):** Non-root `appuser` (UID 1000), frozen `uv sync --frozen --no-dev --no-install-project`, Uvicorn bound to `0.0.0.0:8000` (internal `expose: ["8000"]` only — not published to host), `/app/data/ledgerloop.db` persisted on named volume `ledgerloop_data`, healthcheck polling `http://127.0.0.1:8000/api/v1/health`.
- **`frontend` (`node:22.12-alpine` -> `nginx:1.27-alpine`):** Multi-stage build serving static Vite bundle, SPA fallback (`try_files $uri $uri/ /index.html;`), reverse-proxying `/api/` to `http://backend:8000` with 120s AI timeouts, published strictly on `127.0.0.1:5173:80`, waiting on `backend` `service_healthy`.

## 2. Modified & Added Files
- [compose.yaml](file:///D:/HackwithHyderabad%204.0/compose.yaml) — Fixed `DATABASE_URL=sqlite:////app/data/ledgerloop.db` to match volume mount, removed public `8000:8000` port, bound frontend to `127.0.0.1:5173:80`, added healthchecks, `depends_on: service_healthy`, `restart: unless-stopped`, and `ledgerloop_net`.
- [backend/Dockerfile](file:///D:/HackwithHyderabad%204.0/backend/Dockerfile) — Pinned `python:3.11.11-slim`, non-root `appuser`, `/app/data` permissions, healthcheck.
- [frontend/Dockerfile](file:///D:/HackwithHyderabad%204.0/frontend/Dockerfile) & [frontend/nginx.conf](file:///D:/HackwithHyderabad%204.0/frontend/nginx.conf) — Multi-stage build + Nginx SPA & `/api/` proxy.
- [backend/.dockerignore](file:///D:/HackwithHyderabad%204.0/backend/.dockerignore) & [frontend/.dockerignore](file:///D:/HackwithHyderabad%204.0/frontend/.dockerignore) — Excluded `.env`, `.venv`, `node_modules`, `*.db`, caches, and tests from build contexts.

## 3. Image Build & Container Health Status
- `docker compose config --quiet`: Exit `0`.
- `docker compose up -d --build`: Both images built cleanly; both containers reached `(healthy)`:
  - `hackwithhyderabad40-backend-1`: `Up (healthy)` on `8000/tcp` (internal)
  - `hackwithhyderabad40-frontend-1`: `Up (healthy)` on `127.0.0.1:5173->80/tcp`

## 4. Live API & Persistence Verification
- **Nginx Proxy & System Status:** `GET http://127.0.0.1:5173/api/v1/health` -> `ok`; `GET /api/v1/system/status` -> `db=online`, `mem=configured`, `model=configured`.
- **SPA Nested Route:** `GET http://127.0.0.1:5173/exceptions/EXC-201` -> `200 OK`.
- **Live AI & Decision Flow:** Created isolated case `EXC-6F3C43` -> `POST /propose` (`memory_mode="on"`) returned `request_information` with `10` Hindsight evidence items -> `POST /decision` recorded `DEC-CB5304956F` (`op_status=processing`).
- **Restart & Recreation Persistence:**
  - After `docker compose restart`: `EXC-6F3C43` retained `decisions=1`, `status=under_review`.
  - After `docker compose down` (without `-v`) + `docker compose up -d`: `EXC-6F3C43` retained `decisions=1`, `status=under_review`.

## 5. Browser E2E Verification Against Docker
- Ran `npx playwright test` directly against `http://127.0.0.1:5173` (Docker-hosted Nginx + FastAPI) across all 5 viewports (`1920x1080`, `1440x900`, `1280x720`, `768px`, `390px`) with zero console/page errors and zero horizontal overflow.

## 6. Remaining Limitations
- Local demo deployment only (`127.0.0.1:5173`); production authentication and RBAC remain outside the MVP scope.
