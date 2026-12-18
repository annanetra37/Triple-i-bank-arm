# Deploying the Triple I ESG Materiality Toolkit on Railway

An interactive version of this page (checklist, copy buttons, troubleshooting) is in
[`docs/deploy-guide.html`](deploy-guide.html). Open it in a browser.

## How the pieces fit

```
GitHub repo ──► Railway project   (every service builds the same image from the root Dockerfile)
                 ├── api       FastAPI back end                    public domain
                 ├── web       React front end + guide             public domain  ◄── users open this
                 ├── worker    background engine runs              (optional)
                 ├── nightly   01:15 UTC backup + audit check      (optional, cron)
                 ├── Postgres  database (Railway plugin)
                 └── Redis     job queue (Railway plugin, optional)
```

**Minimum working setup:** `api` + `web` + Postgres. Without Redis the API runs engine jobs itself;
without a bucket, uploaded files are stored in Postgres. Add `worker`, `nightly`, Redis and a bucket
when you go to production.

**One image, four jobs.** The root `railway.json` builds the root `Dockerfile` for every service. When a
service starts, `start.sh` decides what it is from the **service name**:

| Service name contains | It runs |
|---|---|
| `web` or `front` | the web app (sign-in page, app, `/guide.html`) |
| `worker` | the background engine worker |
| `nightly`, `cron` or `backup` | the nightly audit check and backup, then exits |
| anything else | the API (runs database migrations and the first-admin seed, then starts) |

To choose explicitly, add the variable `EMT_ROLE` = `api`, `web`, `worker` or `nightly` to a service.
You never need to set a Root Directory, a config file path or a Dockerfile path.

## Step 1: Create the project and the database

1. Railway → **New Project** → **Deploy from GitHub repo** → choose `Triple-i-bank-arm`.
   Rename the service it creates to `api` (Settings → Service name).
2. In the project: **Create → Database → Add PostgreSQL**.
3. Optional: **Create → Database → Add Redis**.

## Step 2: Add the web service (and the optional ones)

For each extra service: **Create → GitHub Repo → Triple-i-bank-arm**, then rename it (Settings →
Service name):

| Service name | Extra settings |
|---|---|
| `web` | none |
| `worker` *(optional)* | none |
| `nightly` *(optional)* | Settings → **Cron Schedule** `15 1 * * *` (01:15 UTC) |

Do **not** set a Root Directory, a config file or `RAILWAY_DOCKERFILE_PATH`. If you set one earlier,
remove it. Click the purple **Deploy** button at the top of the canvas to apply changes.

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
| `ADMIN_EMAIL` | the first administrator's email (used only while no user exists) |
| `ADMIN_PASSWORD` | a strong temporary password; change it after the first login |
| `SEED_DEMO` | `true` for a test environment (adds the fictional Demo Bank), `false` for production |
| `ENVIRONMENT` | `staging` or `production` |
| `REDIS_URL` *(optional)* | `${{Redis.REDIS_URL}}` |
| `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` *(optional)* | bucket settings (Cloudflare R2: endpoint `https://<account>.r2.cloudflarestorage.com`, region `auto`) |

**web**

| Variable | Value |
|---|---|
| `API_URL` | `https://${{api.RAILWAY_PUBLIC_DOMAIN}}` (with or without `https://`; for example `https://api-production-xxxx.up.railway.app`) |

The browser only talks to the web address: the web service forwards everything under `/api` to
`API_URL`. So the API needs no `CORS_ORIGINS`, and `<web domain>/api/health` shows whether the link works.

**worker** and **nightly**: the same `DATABASE_URL`, `REDIS_URL` and bucket variables as `api`
(and `JWT_SECRET` if you set one). Tip: put the shared ones in **Project Settings → Shared Variables** and reference them.

Secrets live only in Railway variables, never in the repository.

## Step 5: Deploy and check

1. Deploy `api` first. Its deploy logs start with `Starting the toolkit as: api`, then
   `Created admin …` and `Application startup complete`. Its domain + `/health` shows `{"status":"ok"}`.
2. Deploy `web`. Its logs start with `Starting the toolkit as: web`. Open its domain: you get the
   green Triple I sign-in page, and its domain + `/health` shows `ok`.
3. Sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD`. The one-minute tour opens.
4. Account → set up two-factor authentication (required for Admin and Lead reviewer), and change the
   password.
5. Open `https://<web domain>/guide.html` to check the guide.

## Troubleshooting

### The web domain shows `{"detail":"Not Found"}` (and `/health` an error)

That page is the **API** answering: the web service is running as the API. Check, on the web service:

1. **Service name** contains `web` (Settings → Service name), or add the variable `EMT_ROLE` = `web`.
2. **No old overrides:** Settings → Config-as-code is empty, Root Directory is empty, and there is no
   `RAILWAY_DOCKERFILE_PATH` variable. Delete them if present.
3. Click the purple **Deploy** button. The deploy logs must start with `Starting the toolkit as: web`.

### "Railpack could not determine how to build the app" / "Script start.sh not found"

Railway used its automatic builder instead of the Dockerfile. The repository root now has a
`railway.json` and a `Dockerfile`, so this only happens on an old commit: redeploy from the latest
`main`. Check that Root Directory is empty.

### Sign-in says "Failed to fetch", "Cannot reach the server" or "The web service has no API_URL"

The web service cannot pass requests on to the API. Open `<web domain>/api/health`:

- `{"status":"ok"}`: the link works; redeploy web so it runs the latest code, then sign in again.
- "The web service has no API_URL": web service → **Variables** → `API_URL` = the api service's address
  (Settings → Networking of the api service shows it), then **Deploy**.
- "cannot reach the API at …": the address in `API_URL` is wrong, or the api service is not running
  (check its own domain + `/health`).

### API deploy fails at start with a database error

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

Point `DATABASE_URL` of the running services at `emt_app`, and give the api service
`MIGRATION_DATABASE_URL` = `${{Postgres.DATABASE_URL}}` (the owner), which it uses only for migrations
and the first-admin seed at start.

## Verified

The root image was built and run locally once per role, with only the service name set:
`api` ran the migrations and the seed against an empty Postgres, passed `/health` and accepted a login;
`web` served the app, the guide and `/health`, and forwarded `/api` (sign-in, upload and download) to the API; `nightly` checked
the audit chain and exited; `worker` started and asked for `REDIS_URL`.
