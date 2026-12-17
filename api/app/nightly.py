"""Nightly job (Railway cron service): verify the audit hash chain and back up the database.

- Hash chain verification (US-2.3): logs an error and exits non-zero on a break,
  so Railway marks the run failed and alerts.
- pg_dump to the S3 bucket under backups/ with 35-day retention (US-0.4).
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

from . import audit
from .config import get_settings
from .db import SessionLocal

log = logging.getLogger("emt.nightly")
RETENTION_DAYS = 35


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


def backup() -> None:
    s = get_settings()
    if not s.s3_bucket:
        log.warning("S3_BUCKET not set: skipping pg_dump backup (Railway volume backups still apply)")
        return
    import boto3

    url = s.database_url.replace("postgresql+psycopg://", "postgresql://")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, f"emt-{stamp}.dump")
        subprocess.run(["pg_dump", "--format=custom", "--no-owner", "--file", path, url], check=True)
        s3 = boto3.client("s3", endpoint_url=s.s3_endpoint_url, region_name=s.s3_region)
        s3.upload_file(path, s.s3_bucket, f"backups/emt-{stamp}.dump")
        log.info("Backup uploaded: backups/emt-%s.dump", stamp)
        cutoff = datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)
        for obj in s3.list_objects_v2(Bucket=s.s3_bucket, Prefix="backups/").get("Contents", []):
            if obj["LastModified"] < cutoff:
                s3.delete_object(Bucket=s.s3_bucket, Key=obj["Key"])
                log.info("Deleted old backup %s", obj["Key"])


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    ok = verify()
    backup()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
