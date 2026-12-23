# CERSAI Automation Bot

A dashboard and Playwright bot for **public searches** on the official
[CERSAI](https://www.cersai.org.in) portal. CAPTCHA and payment go through a human-in-the-loop
hand-off. Extracted security-interest data and search reports are stored in PostgreSQL.

| Layer | Tech | Folder |
|---|---|---|
| Dashboard | Next.js 15 (App Router, TypeScript) | `frontend/` |
| API | FastAPI | `backend/app/` |
| Browser automation | Playwright (Python) | `backend/worker/` |
| Database | PostgreSQL (SQLAlchemy models) | `backend/app/models.py` |

## Status

| Day | Scope | State |
|---|---|---|
| 1 | Portal inspection, DB schema, FastAPI, Next.js dashboard, Playwright setup | ✅ done |
| 2 | Search submission, CAPTCHA/payment hand-off, extraction, pagination, report download | live search verified (no-match case, report saved); match case pending |
| 3 | Integration, error handling, deployment, demo | planned |

## What the portal allows

Full details are in [docs/PORTAL_FINDINGS.md](docs/PORTAL_FINDINGS.md).

- Public searches: **asset-based** (immovable, movable, intangible), **borrower/debtor-based**,
  and **search report** re-download. No login is needed, but each search has an image CAPTCHA
  and costs **₹10 + tax**, paid through the portal's payment gateway.
- There is no public search by Security Interest registration number.
- The portal returns **403 to headless browsers**. The bot uses a visible browser window,
  which the user also needs to tick the fee declaration and pay. The bot never does either step.

## Local setup

Prerequisites: Python 3.11+, Node 20+, PostgreSQL 14+.

```bash
# database
createdb cersai            # or: psql -c "CREATE DATABASE cersai"

# backend
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium
cp .env.example .env       # set DATABASE_URL, ENCRYPTION_KEY, API_KEY
uvicorn app.main:app --reload --port 8000           # tables are created on startup
# Swagger UI: http://localhost:8000/docs

# frontend
cd ../frontend
npm install
cp .env.example .env.local # BACKEND_URL, BACKEND_API_KEY (= backend API_KEY)
npm run dev                # http://localhost:3000
```

### Check the browser automation (no submission, no fee)

```bash
cd backend
python -m worker.dryrun asset '{"assetCategory":"Immovable","assetType":"Residential","SurveyNumber":"12/3","immovableAssetAddressstate":"Goa","immovableAssetAddressdistrictName":"North Goa","immovableAssetAddresscitytown":"Panaji","immovableAssetAddresspincode":"403001"}'
```

This opens the live portal, fills the form and saves `storage/dryrun/form.png` and `captcha.png`.
It stops before submitting. On Windows, if Smart App Control blocks Playwright's Chromium,
set `BROWSER_CHANNEL=msedge`.

```bash
pytest   # backend unit tests
```

## Environment variables

| Variable | Where | Purpose |
|---|---|---|
| `DATABASE_URL` | backend | SQLAlchemy URL (`postgresql+psycopg://…`) |
| `API_KEY` | backend | Required `X-API-Key` header; empty disables (dev only) |
| `CORS_ORIGINS` | backend | Comma-separated allowed origins |
| `ENCRYPTION_KEY` | backend | Fernet key; PAN / DOB / CKYC inputs are encrypted at rest |
| `STORAGE_DIR` | backend | Where CAPTCHA images, screenshots and reports are stored |
| `HEADLESS` | backend | Keep `false`: the portal blocks headless browsers |
| `BROWSER_CHANNEL` | backend | `""` (bundled Chromium), `msedge` or `chrome` |
| `BACKEND_URL` | frontend | FastAPI URL, used server-side by the `/api` proxy |
| `BACKEND_API_KEY` | frontend | Sent to FastAPI as `X-API-Key`; never exposed to the browser |

## API overview

Interactive docs are at `/docs` (Swagger) and `/redoc`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/searches` | Queue a search: `{category: asset\|debtor\|search_report, params: {portal field id: value}}` |
| GET | `/searches`, `/searches/{id}` | History / detail with logs, results, documents |
| POST | `/searches/{id}/captcha` | Submit the CAPTCHA answer the user read in the dashboard |
| POST | `/searches/{id}/continue` | User finished a manual step (declaration / payment) in the bot window |
| POST | `/searches/{id}/cancel`, `/retry` | Job control |
| GET | `/searches/{id}/captcha.png`, `/screenshot.png` | CAPTCHA image / live view of the bot browser |
| GET | `/records`, `/records/{id}` | Security interests with asset, parties, transaction history |
| GET | `/assets`, `/documents`, `/documents/{id}/download`, `/stats` | Browsing and downloads |

## Database

`search_requests` → `job_logs`, `portal_payloads` (raw portal JSON), `search_results` → `assets` →
`security_interests` → `parties` (borrowers, secured creditor) and `si_transactions`
(creation / modification / satisfaction), plus `documents` (reports, with SHA-256 de-duplication).
Duplicate records are merged on the portal's asset ID and security-interest ID.
