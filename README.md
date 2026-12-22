# CERSAI Automation Bot

A dashboard and Playwright bot that run **public searches** on the official
[CERSAI](https://www.cersai.org.in) portal. It handles CAPTCHA and payment through a
human-in-the-loop hand-off, extracts security-interest and asset data, downloads search
reports, and stores everything in PostgreSQL.

| Layer | Tech |
|---|---|
| Dashboard | Next.js (App Router, TypeScript) |
| API | FastAPI |
| Automation worker | Playwright (Python) |
| Database | PostgreSQL |

> Work in progress. See [docs/PORTAL_FINDINGS.md](docs/PORTAL_FINDINGS.md) for what the portal actually exposes.
