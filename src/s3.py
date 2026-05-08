"""
AWS S3 Data Lake — Upload/download with local filesystem fallback.

When AWS credentials are configured, raw extracts are uploaded to S3
as the "data lake" tier. Without credentials, uses data/raw/ as a
local-only equivalent. This keeps the pipeline runnable on any machine.
"""
from __future__ import annotations
import logging
from pathlib import Path

from src.config import AWS_ACCESS_KEY, AWS_SECRET_KEY, AWS_REGION, S3_BUCKET, USE_S3, DATA_RAW

log = logging.getLogger(__name__)


def _get_client():
    """Create a boto3 S3 client."""
    import boto3
    return boto3.client(
        "s3",
        aws_access_key_id=AWS_ACCESS_KEY,
        aws_secret_access_key=AWS_SECRET_KEY,
        region_name=AWS_REGION,
    )


def upload_to_s3(local_path: Path, s3_key: str | None = None) -> str:
    """
    Upload a file to the S3 data lake bucket.

    Args:
        local_path: Local file path.
        s3_key: S3 object key. Defaults to raw/{filename}.

    Returns:
        The S3 URI (s3://bucket/key) or local path if S3 is not configured.
    """
    if not USE_S3:
        log.info("S3 not configured — file stays local: %s", local_path)
        return str(local_path)

    key = s3_key or f"raw/{local_path.name}"
    client = _get_client()
    client.upload_file(str(local_path), S3_BUCKET, key)
    uri = f"s3://{S3_BUCKET}/{key}"
    log.info("Uploaded %s → %s", local_path.name, uri)
    return uri


def download_from_s3(s3_key: str, local_path: Path) -> Path:
    """
    Download a file from S3 to local storage.

    Falls back to checking local data/raw/ if S3 is not configured.
    """
    if not USE_S3:
        # Check if the file exists locally already
        fallback = DATA_RAW / Path(s3_key).name
        if fallback.exists():
            log.info("S3 not configured — using local: %s", fallback)
            return fallback
        raise FileNotFoundError(f"S3 not configured and {fallback} not found locally")

    client = _get_client()
    local_path.parent.mkdir(parents=True, exist_ok=True)
    client.download_file(S3_BUCKET, s3_key, str(local_path))
    log.info("Downloaded s3://%s/%s → %s", S3_BUCKET, s3_key, local_path)
    return local_path


def list_raw_files() -> list[str]:
    """List raw files in the data lake (S3 or local)."""
    if USE_S3:
        client = _get_client()
        response = client.list_objects_v2(Bucket=S3_BUCKET, Prefix="raw/")
        return [obj["Key"] for obj in response.get("Contents", [])]
    else:
        return [f.name for f in DATA_RAW.iterdir() if f.is_file()]
