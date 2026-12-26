# CERSAI Automation Bot

A dashboard and Playwright bot for **public searches** on the official
[CERSAI](https://www.cersai.org.in) portal. The bot opens the portal, fills in the search form, hands the
CAPTCHA and the ₹10 + GST payment to the user, then pages through the matching records, opens each
record's security-interest details, downloads the official search report and stores everything in
PostgreSQL.

| | URL |
|---|---|
| Dashboard | https://cersai-ai-bot.vercel.app |
| Backend API | https://cersai-bot-api.onrender.com |
| Swagger | https://cersai-bot-api.onrender.com/docs |
| Demo video | https://drive.google.com/file/d/1ou7zdUIfiCySodTLIrhJJP99h7X5rnx8/view |

| Layer | Tech | Folder |
|---|---|---|
| Dashboard | Next.js 15 (App Router, TypeScript) | `frontend/` |
| API | FastAPI | `backend/app/` |
| Browser automation (bot agent) | Playwright (Python) | `backend/worker/`, `agent/` |
| Database | PostgreSQL (SQLAlchemy) | `backend/app/models.py` |

## How it works

```
 Dashboard (Vercel) ──/api proxy──► FastAPI (Render) ──► PostgreSQL (Neon)
                                                              ▲
                     bot agent on the user's PC ──────────────┘
                     (Playwright + real Edge/Chrome window → cersai.org.in)
```

The dashboard and API are hosted. **The bot runs as an agent on the user's own PC**, because:

- the portal answers **HTTP 403 to headless browsers**, so the bot needs a real browser window;
- every search must be **paid by the user** (₹10 + GST through BillDesk), in that window;
- the portal is reached from a normal internet connection, like any user.

The agent registers itself, polls the database for searches assigned to it, and writes everything it
captures (records, CAPTCHA images, live screenshots, reports) to the same database, so it all shows up in
the hosted dashboard. Several testers can each run an agent; a search runs on the agent picked in the form.

### Search flow

1. Dashboard → `POST /searches` (category + portal field values; PAN/DOB/CKYC encrypted at rest).
2. The agent claims the job, opens the portal page, selects the category and fills every field.
3. **CAPTCHA**: the bot screenshots the portal's CAPTCHA into the dashboard; the user types it there
   (or directly in the bot window). Wrong answers are detected and retried with a fresh image.
4. **Payment**: the portal shows the Search Reference No. and fee; the user ticks the declaration and pays
   in the bot window. The bot never ticks the declaration, never enters payment details.
5. **Results**: the bot records the portal's own JSON responses, pages through all results (50 per page),
   selects each asset and opens **Show Details** (security interest, lenders, borrowers, asset owners,
   modification history, satisfaction), then **Go Back** to the next one.
6. **Report**: CERSAI allows one report per search, for one asset. The dashboard asks which asset
   (first one after 3 min), the bot opens it and clicks **Download Report**; the PDF is stored with its
   SHA-256 (duplicates detected). No match → the portal's "No Match Found" report is downloaded instead.
7. Everything is normalised into PostgreSQL and shown in the dashboard (search history, records, reports).

## What the portal allows

Details: [docs/PORTAL_FINDINGS.md](docs/PORTAL_FINDINGS.md).

- Public searches: **asset-based** (immovable, movable, intangible), **borrower/debtor-based** (all 13
  debtor types), and **search report** re-download by Search Reference No. / Transaction ID.
- No public search by Security Interest registration number (it needs an institutional login).
- No results without payment; one report download per search.
- **CAPTCHA is entered by a person.** OCR was deliberately not used: the CAPTCHA exists to stop automated
  access and the portal does not permit solving it automatically, so the task's "manual fallback" is the
  verification method.

## Run the bot agent (testers)

Needs Python 3.11+, Git and Microsoft Edge or Google Chrome. The agent token comes from the project owner.

```powershell
git clone https://github.com/siddhipatil885/CERSAI-AI-Bot.git
cd CERSAI-AI-Bot
powershell -ExecutionPolicy Bypass -File agent\setup.ps1 -Server https://cersai-bot-api.onrender.com -Token <agent token>
powershell -ExecutionPolicy Bypass -File agent\start.ps1
```

macOS / Linux: `./agent/setup.sh https://cersai-bot-api.onrender.com <agent token>` then `./agent/start.sh`.

Keep the agent window open; it shows as **online** on the dashboard's *Bot agent* page. Then start a
search in the dashboard.

## Local development

Prerequisites: Python 3.11+, Node 20+, PostgreSQL 14+.

```bash
createdb cersai

cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env       # set DATABASE_URL, ENCRYPTION_KEY
uvicorn app.main:app --reload --port 8000           # creates/updates tables on startup; Swagger at /docs
python -m worker.run       # the bot agent, in a second terminal

cd ../frontend
npm install
cp .env.example .env.local # BACKEND_URL=http://localhost:8000
npm run dev                # http://localhost:3000
```

### Tests

```bash
cd backend
pytest                                      # normaliser + validation unit tests (synthetic fixtures)
python -m worker.dryrun asset '{"assetCategory":"Immovable","assetType":"Residential","SurveyNumber":"12/3","immovableAssetAddressstate":"Goa","immovableAssetAddressdistrictName":"North Goa","immovableAssetAddresscitytown":"Panaji","immovableAssetAddresspincode":"403001"}'
                                            # fills the LIVE portal form, stops before submitting
python -m tests.sim.results_sim             # bot vs. a local replica of the paid result screens
```

`tests/sim/results_sim.py` reproduces the result screens' DOM and request flow from the portal's own
JavaScript (60 synthetic assets over 2 pages) and runs the real bot code against it: pagination, opening
every record, the report-asset choice and the download. It deletes its synthetic rows afterwards.

## Deployment

1. **Database**: create a free PostgreSQL database (e.g. [Neon](https://neon.tech)) and copy its URL.
2. **API** on [Render](https://render.com): *New → Blueprint* on this repo (uses `render.yaml`, Docker,
   `backend/Dockerfile`). Set `DATABASE_URL`, `API_KEY`, `ENCRYPTION_KEY`, `AGENT_TOKEN`, `CORS_ORIGINS`.
   Tables are created on first start. (Free instances sleep when idle; the first request takes ~1 min.)
3. **Dashboard** on [Vercel](https://vercel.com): import the repo, root directory `frontend`, env
   `BACKEND_URL` (Render URL), `BACKEND_API_KEY` (= `API_KEY`), `NEXT_PUBLIC_API_URL` (Render URL, shown in
   the agent instructions).
4. Give testers the dashboard URL and the agent token.

## Environment variables

| Variable | Where | Purpose |
|---|---|---|
| `DATABASE_URL` | API, agent | PostgreSQL URL (`postgres://…` or `postgresql+psycopg://…`) |
| `API_KEY` | API | Required `X-API-Key` header; empty disables (dev only) |
| `CORS_ORIGINS` | API | Comma-separated allowed origins |
| `ENCRYPTION_KEY` | API, agent | Fernet key; PAN / DOB / CKYC inputs are encrypted at rest |
| `AGENT_TOKEN` | API | Secret for `GET /agent/config`, which the agent setup script uses |
| `STORAGE_BACKEND` | API, agent | `local`, or `db` to keep file copies in PostgreSQL (hosted setup) |
| `STORAGE_DIR` | API, agent | Local folder for CAPTCHA images, screenshots and reports |
| `HEADLESS` | agent | Keep `false`: the portal blocks headless browsers |
| `BROWSER_CHANNEL` | agent | Empty = installed Edge, then Chrome, then Playwright's Chromium |
| `AGENT_NAME` | agent | Name shown in the dashboard (default: computer name) |
| `MAX_DETAIL_RECORDS` | agent | Records whose details are opened per search (default 50) |
| `REPORT_CHOICE_SECONDS` | agent | How long to wait for the report-asset choice (default 180) |
| `BACKEND_URL` | dashboard | API URL, used server-side by the `/api` proxy |
| `BACKEND_API_KEY` | dashboard | Sent to the API as `X-API-Key`; never exposed to the browser |
| `NEXT_PUBLIC_API_URL` | dashboard | Public API URL shown in the agent setup instructions |

## API overview

Full schema in Swagger (`/docs`). All routes except `/health` and `/agent/config` require `X-API-Key`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/searches` | Queue a search: `{category: asset\|debtor\|search_report, params: {portal field id: value}, agent_id?}` |
| GET | `/searches`, `/searches/{id}` | History / detail with logs, results, documents |
| POST | `/searches/{id}/captcha` | CAPTCHA answer typed in the dashboard |
| POST | `/searches/{id}/report-asset` | Which asset's report to download (one per search) |
| POST | `/searches/{id}/continue` | User finished a manual step in the bot window |
| POST | `/searches/{id}/cancel`, `/retry`, `/reprocess` | Job control; reprocess re-reads stored portal JSON |
| GET | `/searches/{id}/captcha.png`, `/screenshot.png` | CAPTCHA image / live view of the bot browser |
| GET | `/records`, `/records/{id}` | Security interests with asset, parties, transaction history |
| GET | `/assets`, `/documents`, `/documents/{id}/download`, `/stats` | Browsing and downloads |
| GET | `/agents` | Bot agents and whether they are online |
| GET | `/agent/config` | Agent settings, `X-Agent-Token` only |

## Database

`search_requests` → `job_logs`, `portal_payloads` (raw portal JSON, the source for re-processing),
`search_results` → `assets` → `security_interests` (status ACTIVE / MODIFIED / SATISFIED, amount,
satisfaction) → `parties` (borrowers, asset owners, secured creditors) and `si_transactions`
(creation / modification / satisfaction), plus `documents` (reports; SHA-256 de-duplication; restricted or
payment-required downloads recorded with a note), `agents` and `stored_files`.
Records are de-duplicated on the portal's asset ID and security-interest ID.

## Verified so far

- Live, paid end-to-end asset search (23 Dec 2026, Search Ref 4070893184481): form filled, CAPTCHA,
  payment, result captured (No Match Found), official CERSAI report PDF downloaded and stored.
- Live form filling for every category (dry runs, no submission).
- The deployed setup (26 Dec 2026): agent installed from a clean clone against the live API, search queued
  from the live dashboard, real portal form filled, portal CAPTCHA shown on the live dashboard.
- Earlier, locally: agent installed from a clean clone with `agent/setup.ps1`, search queued from the
  dashboard, live portal filled, CAPTCHA and live view served to the dashboard through the database.
- The result-screen flow (pagination, details, report choice, download) against the replica above.
