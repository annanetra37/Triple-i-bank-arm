"""File storage (US-0.3): S3-compatible bucket when configured, else Postgres blobs.

Keys are prefixed per tenant: tenants/<tenant_id>/<engagement_id>/...
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from .config import get_settings
from .models import BlobStore


def _s3():
    import boto3

    s = get_settings()
    return boto3.client("s3", endpoint_url=s.s3_endpoint_url, region_name=s.s3_region)


def using_s3() -> bool:
    return bool(get_settings().s3_bucket)


def put(session: Session, key: str, data: bytes, content_type: str | None = None) -> None:
    if using_s3():
        _s3().put_object(Bucket=get_settings().s3_bucket, Key=key, Body=data,
                         ContentType=content_type or "application/octet-stream")
    else:
        session.merge(BlobStore(key=key, data=data))


def get(session: Session, key: str) -> bytes:
    if using_s3():
        return _s3().get_object(Bucket=get_settings().s3_bucket, Key=key)["Body"].read()
    blob = session.get(BlobStore, key)
    if blob is None:
        raise FileNotFoundError(key)
    return blob.data


def signed_url(key: str, filename: str, seconds: int = 300) -> str | None:
    """Short-lived signed download URL (S3 only); None means stream through the API."""
    if not using_s3():
        return None
    return _s3().generate_presigned_url(
        "get_object",
        Params={"Bucket": get_settings().s3_bucket, "Key": key,
                "ResponseContentDisposition": f'attachment; filename="{filename}"'},
        ExpiresIn=seconds,
    )


def direct_upload() -> bool:
    """Browser uploads straight to the bucket with a signed URL (needs CORS on the bucket)."""
    return using_s3() and bool(get_settings().s3_direct_upload)


def signed_put_url(key: str, content_type: str | None, seconds: int = 600) -> str:
    params = {"Bucket": get_settings().s3_bucket, "Key": key}
    if content_type:
        params["ContentType"] = content_type
    return _s3().generate_presigned_url("put_object", Params=params, ExpiresIn=seconds)


def bucket_report() -> dict:
    """For the nightly job: versioning on and no public access (US-0.3)."""
    if not using_s3():
        return {"bucket": None}
    c, b = _s3(), get_settings().s3_bucket
    out: dict = {"bucket": b}
    try:
        out["versioning"] = c.get_bucket_versioning(Bucket=b).get("Status", "Off")
    except Exception as e:  # provider may not support it
        out["versioning"] = f"unknown ({e.__class__.__name__})"
    try:
        cfg = c.get_public_access_block(Bucket=b)["PublicAccessBlockConfiguration"]
        out["public_access_blocked"] = all(cfg.values())
    except Exception as e:
        out["public_access_blocked"] = f"unknown ({e.__class__.__name__})"
    return out
