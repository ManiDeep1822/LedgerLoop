import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from app.core.config import Settings

ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "text/csv",
    "application/csv",
    "text/plain",
}

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(filename: str) -> str:
    base = os.path.basename(filename or "upload.bin").strip()
    cleaned = SAFE_FILENAME_RE.sub("_", base).strip("._")
    return (cleaned or "upload.bin")[:120]


def detect_magic_content_type(data: bytes, filename: str) -> str:
    """Inspect magic bytes + extension without trusting client Content-Type."""
    if data.startswith(b"%PDF"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        try:
            text = data[:4096].decode("utf-8")
            if "," in text or "\n" in text:
                return "text/csv"
        except UnicodeDecodeError:
            pass
    raise ValueError("Unsupported or invalid file signature. Allowed: PDF, PNG, JPEG, CSV.")


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class StoredObject:
    bucket: str
    key: str
    sha256: str
    size_bytes: int
    content_type: str


class S3StorageAdapter:
    """Tenant-isolated S3/MinIO object storage adapter."""

    def __init__(self, settings: Settings, local_fallback_dir: Path | None = None) -> None:
        self.settings = settings
        self.bucket = settings.s3_bucket
        self._local_dir = local_fallback_dir or Path("data/object_store")
        self._client = None
        if settings.s3_endpoint_url:
            self._client = boto3.client(
                "s3",
                endpoint_url=settings.s3_endpoint_url,
                aws_access_key_id=settings.s3_access_key,
                aws_secret_access_key=settings.s3_secret_key,
                region_name=settings.s3_region,
                config=Config(signature_version="s3v4"),
            )

    @property
    def is_s3_configured(self) -> bool:
        return self._client is not None

    def ensure_bucket(self) -> None:
        if self._client is None:
            self._local_dir.mkdir(parents=True, exist_ok=True)
            return
        try:
            self._client.head_bucket(Bucket=self.bucket)
        except ClientError:
            self._client.create_bucket(Bucket=self.bucket)

    @staticmethod
    def build_tenant_key(org_id: str, doc_id: str, version: int, sha256_hash: str) -> str:
        safe_org = re.sub(r"[^A-Za-z0-9_-]", "", org_id)
        safe_doc = re.sub(r"[^A-Za-z0-9_-]", "", doc_id)
        return f"orgs/{safe_org}/documents/{safe_doc}/v{version}/{sha256_hash[:16]}"

    def put_bytes(
        self,
        *,
        org_id: str,
        doc_id: str,
        version: int,
        data: bytes,
        content_type: str,
    ) -> StoredObject:
        sha256_hash = compute_sha256(data)
        key = self.build_tenant_key(org_id, doc_id, version, sha256_hash)
        if self._client is not None:
            self.ensure_bucket()
            self._client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
                Metadata={"org_id": org_id, "document_id": doc_id, "sha256": sha256_hash},
            )
        else:
            target = self._local_dir / key
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return StoredObject(
            bucket=self.bucket,
            key=key,
            sha256=sha256_hash,
            size_bytes=len(data),
            content_type=content_type,
        )

    def get_bytes(self, *, key: str) -> bytes:
        if self._client is not None:
            resp = self._client.get_object(Bucket=self.bucket, Key=key)
            return resp["Body"].read()
        target = self._local_dir / key
        return target.read_bytes()

    def generate_presigned_url(self, *, key: str, expires_seconds: int = 300) -> str | None:
        if self._client is None:
            return None
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires_seconds,
        )
