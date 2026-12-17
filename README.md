# ESG Materiality Toolkit (EMT)

A web application where consultants and banks run the IFRS S1/S2 preparation cycle for a bank:

documents → loan book → materiality screening (Layers 1–3) → grouping → scoring → engine run
→ quality checks → client exports, with every change recorded in a tamper-evident audit log.

| Part | Technology | Folder | Railway service |
|---|---|---|---|
| Front end | React + TypeScript (Vite), TanStack Query | `web/` | `web` |
| API | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic | `api/` | `api` |
| Engine | Pure Python package `emt_engine` (snapshot in → results out) | `engine/` | imported by api and worker |
| Background jobs | RQ on Redis | `worker/` (uses the api image) | `worker` |
| Nightly | Audit-chain verification and pg_dump backup | `nightly/` (uses the api image) | `nightly` (cron) |
| Database | PostgreSQL 16 | – | Railway Postgres |
| Files | S3-compatible bucket (falls back to Postgres) | – | external |

- **Deploy on Railway:** [docs/DEPLOY_RAILWAY.md](docs/DEPLOY_RAILWAY.md), or the interactive checklist [docs/deploy-guide.html](docs/deploy-guide.html)
- **What is built, and what is not yet:** [docs/BACKLOG_STATUS.md](docs/BACKLOG_STATUS.md)
- **User guide and A-to-Z map (interactive):** `web/public/guide.html`, served by the app at `/guide.html`. The journey content shared by the app and the guide is in `web/public/journey.js`
- **Loading the real V15 library and data:** [docs/DATA_IMPORT.md](docs/DATA_IMPORT.md)
- **Backups and restore:** [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md)

## Run it locally

You need Python 3.12, Node 22, PostgreSQL 16 (Redis is optional).

```bash
createdb emt
```

```bash
python3.12 -m venv .venv && . .venv/bin/activate && pip install -r api/requirements.txt -e engine pytest httpx ruff
```

```bash
cd api && cp ../.env.example .env && python -m alembic upgrade head && python -m app.seed && uvicorn app.main:app --reload
```

In a second terminal:

```bash
cd web && npm install && npm run dev
```

Open http://localhost:5173 and sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env`.
With `SEED_DEMO=true` you get a fictional "Demo Bank" engagement with sample data on every screen.

## Tests

```bash
createdb emt_test && python -m pytest -q
```

- `tests/test_engine.py`: every scoring, Layer 2, Layer 3 and quality-check rule.
- `tests/api/test_flow.py`: tenant isolation, role permissions, mandatory reasons, read-only approved steps,
  append-only audit table, hash-chain verification, run reproducibility, lineage, upload versions,
  loan book cleaning and the export register.

## Important: demo content

The library seeded here (`DEMO-2026.1`: 38 topics, 10 requirements, 15 request items, 5 peers, method weights)
is **illustrative**, so the tool works out of the box. Before a real engagement, import the V15 library
(378 requirements, 75 topics, 204 questions, sheet 7 weights and anchors, the five peers) as described in
`docs/DATA_IMPORT.md`, then publish it as a new library version.
