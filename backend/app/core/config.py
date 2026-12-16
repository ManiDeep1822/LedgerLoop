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
    synthetic_demo_org_ids: str = Field(default="")

    # ERP-A Auth, JWT, MFA & Email settings
    jwt_secret_key: str = Field(
        default_factory=lambda: os.environ.get("JWT_SECRET_KEY") or secrets.token_urlsafe(48)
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
    previous_mfa_encryption_keys: str = Field(default="")
    cookie_secure: bool = Field(default=False)
    admin_bootstrap_token: str = Field(default="")
    resend_api_key: str = Field(default="")
    email_from: str = Field(default="noreply@ledgerloop.local")
    trusted_hosts: str = Field(default="localhost,127.0.0.1,testserver,backend")
    db_statement_timeout_ms: int = Field(default=30000)
    rate_limit_enabled: bool = Field(default=True)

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
    def trusted_host_list(self) -> list[str]:
        return [h.strip() for h in self.trusted_hosts.split(",") if h.strip()]

    @property
    def previous_mfa_key_list(self) -> list[str]:
        return [k.strip() for k in self.previous_mfa_encryption_keys.split(",") if k.strip()]

    @property
    def effective_migration_url(self) -> str:
        return self.migration_database_url or self.database_url


def validate_production_settings(settings: Settings) -> None:
    """Fail closed if production security invariants are violated."""
    if settings.app_env != "production":
        return
    errors: list[str] = []
    if not settings.jwt_secret_key or len(settings.jwt_secret_key) < 32:
        errors.append("JWT_SECRET_KEY must be at least 32 characters in production.")
    elif settings.jwt_secret_key.startswith("dev-local-"):
        errors.append("Development fallback JWT_SECRET_KEY is not permitted in production.")
    if not settings.mfa_encryption_key:
        errors.append("MFA_ENCRYPTION_KEY must be explicitly set in production.")
    elif settings.mfa_encryption_key == "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=":
        errors.append("Development fallback MFA_ENCRYPTION_KEY is not permitted in production.")
    else:
        try:
            Fernet(settings.mfa_encryption_key.encode("utf-8"))
        except Exception:
            errors.append("MFA_ENCRYPTION_KEY must be a valid 32-byte URL-safe base64 Fernet key.")
    if not settings.cookie_secure:
        errors.append("COOKIE_SECURE must be true in production.")
    if settings.demo_reset_enabled:
        errors.append("DEMO_RESET_ENABLED must be false in production.")
    if "*" in settings.cors_origin_list or not settings.cors_origin_list:
        errors.append(
            "CORS_ORIGINS must be explicitly restricted and cannot include '*' in production."
        )
    if "*" in settings.trusted_host_list or not settings.trusted_host_list:
        errors.append("TRUSTED_HOSTS must be explicitly set and cannot include '*' in production.")
    if settings.database_url.startswith("sqlite"):
        errors.append("SQLite DATABASE_URL is not permitted in production.")
    if errors:
        raise RuntimeError("Invalid production configuration: " + " ".join(errors))


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.app_env == "production" and (
        not os.environ.get("JWT_SECRET_KEY") or not os.environ.get("MFA_ENCRYPTION_KEY")
    ):
        raise RuntimeError(
            "JWT_SECRET_KEY and MFA_ENCRYPTION_KEY must be explicitly set in production."
        )
    validate_production_settings(settings)
    return settings
