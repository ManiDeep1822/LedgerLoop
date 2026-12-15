import os
import secrets
from functools import lru_cache

from cryptography.fernet import Fernet
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development")
    database_url: str = Field(default="sqlite:///./ledgerloop.db")
    migration_database_url: str = Field(default="")
    hindsight_base_url: str = Field(default="")
    hindsight_api_key: str = Field(default="")
    hindsight_demo_bank: str = Field(default="ledgerloop-demo")
    hindsight_evaluation_bank_prefix: str = Field(default="ledgerloop-eval")
    groq_api_key: str = Field(default="")
    groq_model: str = Field(default="openai/gpt-oss-120b")
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")
    demo_reset_enabled: bool = Field(default=False)

    # ERP-A Auth, JWT, MFA & Email settings
    jwt_secret_key: str = Field(
        default_factory=lambda: (
            os.environ.get("JWT_SECRET_KEY") or secrets.token_urlsafe(48)
        )
    )
    jwt_issuer: str = Field(default="ledgerloop")
    jwt_audience: str = Field(default="ledgerloop-api")
    jwt_access_minutes: int = Field(default=15)
    refresh_token_days: int = Field(default=7)
    mfa_encryption_key: str = Field(
        default_factory=lambda: (
            os.environ.get("MFA_ENCRYPTION_KEY") or Fernet.generate_key().decode()
        )
    )
    cookie_secure: bool = Field(default=False)
    admin_bootstrap_token: str = Field(default="")
    resend_api_key: str = Field(default="")
    email_from: str = Field(default="noreply@ledgerloop.local")

    # ERP-B S3/MinIO, ClamAV & Document Processing settings
    s3_endpoint_url: str = Field(default="")
    s3_access_key: str = Field(default="ledgerloop_minio")
    s3_secret_key: str = Field(default="ledgerloop_minio_secret")
    s3_bucket: str = Field(default="ledgerloop-docs")
    s3_region: str = Field(default="ap-south-1")
    clamav_host: str = Field(default="")
    clamav_port: int = Field(default=3310)
    clamav_required: bool = Field(default=False)
    max_upload_bytes: int = Field(default=15 * 1024 * 1024)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def effective_migration_url(self) -> str:
        return self.migration_database_url or self.database_url


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.app_env == "production" and (
        not os.environ.get("JWT_SECRET_KEY") or not os.environ.get("MFA_ENCRYPTION_KEY")
    ):
        raise RuntimeError(
            "JWT_SECRET_KEY and MFA_ENCRYPTION_KEY must be explicitly set in production."
        )
    return settings
