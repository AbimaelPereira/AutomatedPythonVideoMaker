"""Upload ao R2 pela API S3 (sem passar pelo limite de corpo do Worker)."""

from pathlib import Path
from typing import Protocol

from app.core.config import settings
from app.core.external import ExternalError


class Bucket(Protocol):
    def upload(self, path: Path, key: str, content_type: str) -> None: ...


class R2Bucket:
    def __init__(self):
        if not (settings.R2_ACCOUNT_ID and settings.R2_ACCESS_KEY_ID and settings.R2_SECRET_ACCESS_KEY):
            raise RuntimeError("R2_ACCOUNT_ID/R2_ACCESS_KEY_ID/R2_SECRET_ACCESS_KEY não configurados")
        import boto3  # import tardio

        self.s3 = boto3.client(
            "s3", endpoint_url=f"https://{settings.R2_ACCOUNT_ID}.r2.cloudflarestorage.com", region_name="auto",
            aws_access_key_id=settings.R2_ACCESS_KEY_ID, aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY)

    def upload(self, path: Path, key: str, content_type: str) -> None:
        try:
            self.s3.upload_file(str(path), settings.R2_BUCKET, key, ExtraArgs={"ContentType": content_type})
        except Exception as e:  # noqa: BLE001
            raise ExternalError(f"r2: {type(e).__name__}: {str(e)[:300]}") from None
