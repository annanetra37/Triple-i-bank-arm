# Deploying the Triple I ESG Materiality Toolkit on Railway

An interactive version of this page (checklist, copy buttons, troubleshooting) is in
[`docs/deploy-guide.html`](deploy-guide.html). Open it in a browser.

## How the pieces fit

```
GitHub repo ──► Railway project
                 ├── api       FastAPI back end      (api/Dockerfile)   public domain
                 ├── web       React front end       (web/Dockerfile)   public domain  ◄── users open this
                 ├── worker    background engine runs (api/Dockerfile, optional)
                 ├── nightly   01:15 UTC backup + audit check (api/Dockerfile, cron, optional)
                 ├── Postgres  database (Railway plugin)
                 └── Redis     job queue (Railway plugin, optional)
```

**Minimum working setup:** `api` + `web` + Postgres. Without Redis the API runs engine jobs itself;
without a bucket, uploaded files are stored in Postgres. Add `worker`, `nightly`, Redis and a bucket
when you go to production.

The repository is a monorepo. Every service is built **from the repository root** (the API image also
needs the `engine/` folder), so **never set a Root Directory** on a service. Instead, each service points
at its own config file. That is the one setting people miss (see troubleshooting below).

## Step 1: Create the project and the database

1. Railway → **New Project** → **Deploy from GitHub repo** → choose `Triple-i-bank-arm`.
   Railway creates a first service from the repo. Because the repository root has a `railway.json`, this
   first service builds the **API**. Rename it to `api` (Settings → Service name).
2. In the project: **Create → Database → Add PostgreSQL**.
3. Optional: **Create → Database → Add Redis**.

## Step 2: Add the web service (and the optional ones)

For each extra service: **Create → GitHub Repo → Triple-i-bank-arm**, then open the new service →
**Settings → Config-as-code → Railway config file** and enter the path:

| Service name | Railway config file | What it does |
|---|---|---|
| `api` | `/api/railway.json` (or leave empty: the root `railway.json` is the API) | FastAPI. Pre-deploy runs `alembic upgrade head` and the seed; health check `/health` |
| `web` | `/web/railway.json` | Builds the React app and serves it, plus the guide at `/guide.html`; health check `/health` |
| `worker` *(optional)* | `/worker/railway.json` | Runs engine jobs from Redis (`python -m app.worker`) |
| `nightly` *(optional)* | `/nightly/railway.json` | Cron at 01:15 UTC: verifies the audit hash chain and uploads a database dump to the bucket |

Do **not** set "Root Directory" for any of them.

## Step 3: Public domains

`api` → Settings → Networking → **Generate Domain**. Do the same for `web`.

## Step 4: Variables

Set these on each service (Variables tab). `${{...}}` are Railway references: type them exactly and
Railway fills in the value.

**api**

| Variable | Value |
|---|---|
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` |
| `JWT_SECRET` *(optional)* | leave it out: the app generates a strong secret once and keeps it in the database. If you set one, use 32+ random characters |
| `CORS_ORIGINS` | `https://${{web.RAILWAY_PUBLIC_DOMAIN}}` |
| `ADMIN_EMAIL` | the first administrator's email (used only while no user exists) |
| `ADMIN_PASSWORD` | a strong temporary password; change it after the first login |
| `SEED_DEMO` | `true` for a test environment (adds the fictional Demo Bank), `false` for production |
| `ENVIRONMENT` | `staging` or `production` |
| `REDIS_URL` *(optional)* | `${{Redis.REDIS_URL}}` |
| `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` *(optional)* | bucket settings (Cloudflare R2: endpoint `https://<account>.r2.cloudflarestorage.com`, region `auto`) |

**web**

| Variable | Value |
|---|---|
| `API_URL` | `https://${{api.RAILWAY_PUBLIC_DOMAIN}}` |

**worker** and **nightly**: the same `DATABASE_URL`, `REDIS_URL` and bucket variables as `api`
(and `JWT_SECRET` if you set one). Tip: put the shared ones in **Project Settings → Shared Variables** and reference them.

Secrets live only in Railway variables, never in the repository.

## Step 5: Deploy and check

1. Deploy `api` first. In its deploy logs you should see the pre-deploy step print
   `Created admin …`, then the health check pass.
2. Deploy `web`. Open its domain: you get the green Triple I sign-in page.
3. Sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD`. The one-minute tour opens.
4. Account → set up two-factor authentication (required for Admin and Lead reviewer), and change the
   password.
5. Open `https://<web domain>/guide.html` to check the guide.

## Troubleshooting

### "Railpack could not determine how to build the app" / "Script start.sh not found"

Railway used its automatic builder (Railpack) on the repository root instead of our Dockerfiles. It
happens when a service has no config file and no root `railway.json`. The repository now has a root
`railway.json`, so a fresh service builds the API. To fix an existing service:

1. Open the failing service → **Settings → Config-as-code → Railway config file**.
2. Enter `/api/railway.json` (or `/web/railway.json` for the web service, and so on).
3. Check that **Root Directory** is empty and **Builder** shows *Dockerfile*.
4. **Deploy** again (or push a commit).

### Build passes but the web app shows "Failed to fetch" or cannot sign in

`API_URL` on `web` must be the API's public `https://` address, and `CORS_ORIGINS` on `api` must be the
web's public `https://` address. Change them and redeploy both.

### API deploy fails at pre-deploy with a database error

`DATABASE_URL` is missing or does not reference the Postgres service. Set it to
`${{Postgres.DATABASE_URL}}`. Both `postgres://` and `postgresql://` forms are accepted.

### "DATABASE_URL is not set" on start

The service has no database address. Open the service → **Variables** → **New Variable**:
`DATABASE_URL` = `${{Postgres.DATABASE_URL}}` (if your database service has another name, use that
name instead of `Postgres`). Redeploy. A log that ends in `input_value={}` means *no* variables reached
the service. Check:

1. **A database exists:** the canvas shows a Postgres box (else **+ Create → Database → PostgreSQL**).
2. **Right service:** add the variable to the service whose logs show the error; api, worker and
   nightly each need their own `DATABASE_URL`.
3. **Applied:** Railway holds variable changes until you click the **Deploy** button at the top of
   the canvas ("Apply N changes").
4. **Resolved:** the eye icon next to `DATABASE_URL` must show a `postgresql://…` address. If it is
   empty, the name inside `${{…}}` does not match the database service (the app then says
   "DATABASE_URL is empty").

### "JWT_SECRET must be set…" or "JWT_SECRET is too short"

"must be set" came from an earlier version: redeploy the latest code, which no longer needs the
variable. "too short": either delete `JWT_SECRET` (the app then generates and stores its own) or set it
to a random string of 32+ characters.

### The first admin cannot sign in

`ADMIN_EMAIL` / `ADMIN_PASSWORD` are only used when the database has no users yet. If you changed them
after the first deploy, sign in with the original values, or ask someone with Admin access to reset
the password.

## Environments, CI and releases

- **staging**: the default environment, connected to `main`: every merge deploys.
- **production**: Project Settings → Environments → New environment (duplicate staging), then set each
  production service's trigger branch to `production`. Release = fast-forward `production` to a tag.
- **PR previews**: Project Settings → Environments → enable PR environments.
- CI (`.github/workflows/ci.yml`) runs lint, type checks, the migration check, all tests and the
  dependency scans on every push. Turn on **Wait for CI** on each service so a red build never deploys.

## Bucket (production)

- Turn **versioning on** and block all public access.
- Keys are written as `tenants/<tenant_id>/<engagement_id>/...`, plus `backups/` for nightly dumps.
- With a bucket, downloads use short-lived signed URLs (5 minutes), each logged in the audit trail.

## Database role hardening (optional)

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

## Verified

Both images were built and run locally from this repository: the API image ran the migrations and the
seed against an empty Postgres, passed `/health` and accepted a login; the web image served the app,
the guide, `journey.js`, the fonts and `/health`, and wrote `config.js` from `API_URL`.
