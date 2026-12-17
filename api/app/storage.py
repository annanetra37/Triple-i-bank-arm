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
