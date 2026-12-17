# Deploying EMT on Railway

The repository is a monorepo. All Dockerfiles use the **repository root** as build context
(the API image includes the sibling `engine/` package), so every Railway service is created from the
same repository, with **no root directory set**, and points at its own config file.

## 1. Create the project

1. In Railway, create a new project → Deploy from GitHub repo → choose this repository.
2. Add a database: **New → Database → PostgreSQL**.
3. Add **New → Database → Redis**.

## 2. Create the services

Create four services from the same GitHub repository (New → GitHub Repo). For each one, open
Settings → Config-as-code and set the config file path:

| Service name | Config file | What it does |
|---|---|---|
| `api` | `/api/railway.json` | FastAPI. Runs `alembic upgrade head` and the idempotent seed as the pre-deploy command; health check `/health`. |
| `worker` | `/worker/railway.json` | RQ worker for engine runs (`python -m app.worker`). |
| `web` | `/web/railway.json` | Builds the React app and serves it (`node server.mjs`); health check `/health`. |
| `nightly` | `/nightly/railway.json` | Cron (01:15 UTC): verifies the audit hash chain and uploads a pg_dump to the bucket. |

Generate a public domain for `api` and `web` (Settings → Networking → Generate Domain).

## 3. Variables

Put the shared ones in **Project → Shared Variables** and reference them from `api`, `worker` and `nightly`.

| Variable | Value | Services |
|---|---|---|
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` | api, worker, nightly |
| `REDIS_URL` | `${{Redis.REDIS_URL}}` | api, worker |
| `JWT_SECRET` | 64+ random characters (e.g. `openssl rand -hex 48`) | api, worker |
| `CORS_ORIGINS` | `https://${{web.RAILWAY_PUBLIC_DOMAIN}}` | api |
| `ENVIRONMENT` | `staging` or `production` | api |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | first admin (used only when no user exists) | api |
| `SEED_DEMO` | `true` in staging, `false` in production | api |
| `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | bucket credentials (R2: endpoint `https://<account>.r2.cloudflarestorage.com`, region `auto`) | api, worker, nightly |
| `API_URL` | `https://${{api.RAILWAY_PUBLIC_DOMAIN}}` | web |

Secrets live only in Railway variables (never in the repository).

Without `REDIS_URL` the API runs engine jobs inline, so a minimal deployment is just `api` + `web` + Postgres.
Without `S3_BUCKET` uploaded files are stored in Postgres (fine for a pilot; use a bucket for production
because the backlog requires bucket versioning and per-tenant prefixes, which the storage layer already uses).

## 4. Bucket (US-0.3)

- Turn **versioning on** and block all public access.
- Keys are written as `tenants/<tenant_id>/<engagement_id>/...`, plus `backups/` for nightly dumps.
- With S3 configured, document downloads use short-lived signed URLs (5 minutes) after an audit event is written.

## 5. Environments

- **staging**: the default environment, connected to `main`: every merge deploys.
- **production**: Project Settings → Environments → New environment (duplicate staging), then in each
  service of production set the trigger branch to `production`. Release = push a tag and fast-forward
  `production` to it.
- **PR previews**: Project Settings → Environments → enable PR environments.

CI (`.github/workflows/ci.yml`) runs lint, type checks, the migration up/down check, all tests and the
dependency vulnerability scans on every push. In Railway, enable "Wait for CI" on each service so a red
build never deploys.

## 6. First login

1. Open the `web` domain and sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
2. Account → set up two-factor authentication (mandatory for Admin and Lead reviewer).
3. Banks and users → add the bank, invite the team. Change the admin password.

## 7. Database role hardening (optional)

The audit table is protected by a trigger that rejects UPDATE, DELETE and TRUNCATE for every user.
For defence in depth, run the app with a restricted role:

```sql
CREATE ROLE emt_app LOGIN PASSWORD '...';
GRANT CONNECT ON DATABASE railway TO emt_app;
GRANT USAGE ON SCHEMA public TO emt_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO emt_app;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM emt_app;
```

Keep the owner role for migrations (pre-deploy) and point `DATABASE_URL` of the running services at `emt_app`.
