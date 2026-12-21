"""Nightly job (Railway cron service): verify the audit hash chain and back up the database.

- Hash chain verification (US-2.3): logs an error and exits non-zero on a break,
  so Railway marks the run failed and alerts.
- pg_dump to the S3 bucket under backups/ with 35-day retention (US-0.4).
- Restore drill (US-0.4, RESTORE_CHECK=true): the fresh dump is restored into a scratch database and
  its audit events are counted against the live database, so every backup is proven restorable.
- Bucket report (US-0.3): warns if versioning is off or public access is not blocked.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

from . import audit, monitoring
from .config import get_settings
from .db import SessionLocal

log = logging.getLogger("emt.nightly")
RETENTION_DAYS = 35


def _pg_url() -> str:
    return get_settings().database_url.replace("postgresql+psycopg://", "postgresql://")


def dump_to(path: str) -> None:
    subprocess.run(["pg_dump", "--format=custom", "--no-owner", "--file", path, _pg_url()], check=True)


def restore_check(path: str) -> bool:
    """Restore the dump into a scratch database and compare audit event counts with the live one."""
    from urllib.parse import urlsplit, urlunsplit

    from sqlalchemy import create_engine, text

    live = _pg_url()
    parts = urlsplit(live)
    scratch_name = "emt_restore_check"
    scratch = urlunsplit(parts._replace(path="/" + scratch_name))
    admin = create_engine(get_settings().sqlalchemy_url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{scratch_name}"'))
            c.execute(text(f'CREATE DATABASE "{scratch_name}"'))
        subprocess.run(["pg_restore", "--no-owner", "--exit-on-error", "--dbname", scratch, path], check=True)
        with admin.connect() as c:
            live_n = c.execute(text("SELECT count(*) FROM audit_events")).scalar_one()
        restored = create_engine(scratch.replace("postgresql://", "postgresql+psycopg://", 1))
        with restored.connect() as c:
            got = c.execute(text("SELECT count(*) FROM audit_events")).scalar_one()
        restored.dispose()
        ok = got > 0 and got <= live_n
        (log.info if ok else log.error)("Restore check %s: %s audit events restored (live: %s)",
                                         "OK" if ok else "FAILED", got, live_n)
        return ok
    except Exception as e:  # noqa: BLE001
        log.error("Restore check FAILED: %s", e)
        return False
    finally:
        try:
            with admin.connect() as c:
                c.execute(text(f'DROP DATABASE IF EXISTS "{scratch_name}"'))
        except Exception:  # noqa: BLE001
            pass
        admin.dispose()


def bucket_check() -> None:
    from .storage import bucket_report

    try:
        r = bucket_report()
    except Exception as e:  # noqa: BLE001
        log.warning("Bucket check skipped: %s", e)
        return
    if not r.get("bucket"):
        return
    if r.get("versioning") != "Enabled":
        log.warning("Bucket %s: versioning is %s. Turn it on so files are never overwritten (US-0.3).",
                    r["bucket"], r.get("versioning"))
    if r.get("public_access_blocked") is not True:
        log.warning("Bucket %s: public access block is %s. Block public access (US-0.3).",
                    r["bucket"], r.get("public_access_blocked"))
    log.info("Bucket report: %s", r)


def verify() -> bool:
    db = SessionLocal()
    try:
        res = audit.verify_chain(db)
    finally:
        db.close()
    if res["ok"]:
        log.info("Audit chain OK: %s events", res["events_checked"])
    else:
        log.error("AUDIT CHAIN BROKEN at seq %s (event %s)", res.get("broken_at_seq"), res.get("event_id"))
    return res["ok"]


def backup() -> bool:
    """Dump, optionally prove the dump restores, upload to the bucket, prune old dumps."""
    s = get_settings()
    check = os.environ.get("RESTORE_CHECK", "").lower() in ("1", "true", "yes")
    if not s.s3_bucket and not check:
        log.warning("S3_BUCKET not set: skipping pg_dump backup (Railway volume backups still apply)")
        return True
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    ok = True
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, f"emt-{stamp}.dump")
        dump_to(path)
        log.info("Database dumped (%s bytes)", os.path.getsize(path))
        if check:
            ok = restore_check(path)
        if not s.s3_bucket:
            return ok
        import boto3

        s3 = boto3.client("s3", endpoint_url=s.s3_endpoint_url, region_name=s.s3_region)
        s3.upload_file(path, s.s3_bucket, f"backups/emt-{stamp}.dump")
        log.info("Backup uploaded: backups/emt-%s.dump", stamp)
        cutoff = datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)
        for obj in s3.list_objects_v2(Bucket=s.s3_bucket, Prefix="backups/").get("Contents", []):
            if obj["LastModified"] < cutoff:
                s3.delete_object(Bucket=s.s3_bucket, Key=obj["Key"])
                log.info("Deleted old backup %s", obj["Key"])
    return ok


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    sentry = monitoring.init("nightly")
    ok = verify()
    ok = backup() and ok
    bucket_check()
    try:
        from . import reminders

        with SessionLocal() as db:
            audit.set_context(db, audit.AuditContext(user_email="system:nightly"))
            sent = sum(r["reminded"] for r in reminders.run_all(db))
        log.info("Overdue-request reminders: %s", sent)
    except Exception:  # reminders must never stop the backup job
        log.exception("Reminders failed")
    if not ok and sentry:
        import sentry_sdk

        sentry_sdk.capture_message("Nightly check failed: audit chain, backup or restore check", level="error")
        sentry_sdk.flush(10)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
