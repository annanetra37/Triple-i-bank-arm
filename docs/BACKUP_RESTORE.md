# Backups and restore (US-0.4)

Two layers:

1. **Railway Postgres backups**: enable them on the Postgres service (Backups tab).
2. **Nightly pg_dump** by the `nightly` cron service to `s3://$S3_BUCKET/backups/emt-<timestamp>.dump`,
   35-day retention. The same job verifies the audit hash chain and fails (Railway alerts) on a break.

## Restore (test this once on staging)

```bash
aws s3 cp s3://$S3_BUCKET/backups/emt-20260101T011500Z.dump ./emt.dump
```

```bash
pg_restore --clean --if-exists --no-owner --dbname "$DATABASE_URL" ./emt.dump
```

Then open the app → Audit log as Admin: the banner must read "Hash chain verified".
Record the restore test (date, dump used, result) in the project log.
