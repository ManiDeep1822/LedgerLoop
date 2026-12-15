from functools import lru_cache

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
    hindsight_base_url: str = Field(default="")
    hindsight_api_key: str = Field(default="")
    hindsight_demo_bank: str = Field(default="ledgerloop-demo")
    hindsight_evaluation_bank_prefix: str = Field(default="ledgerloop-eval")
    groq_api_key: str = Field(default="")
    groq_model: str = Field(default="openai/gpt-oss-120b")
    cors_origins: str = Field(default="http://localhost:5173")
    demo_reset_enabled: bool = Field(default=False)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
