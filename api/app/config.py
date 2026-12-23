from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    environment: Literal["development", "production"] = "development"
    database_url: str = "postgresql+psycopg://faxwell:faxwell@localhost:5432/faxwell"
    storage_dir: Path = Path("./storage")

    # "claude" reads documents with the Claude API. "rules" is an offline label
    # matcher that only understands the bundled sample layouts; it uses no AI.
    extractor: Literal["claude", "rules"] = "rules"
    claude_model: str = "claude-opus-5-6"
    claude_effort: Literal["low", "medium", "high"] = "medium"
    # USD per million tokens, used only for the cost estimate on the insights page.
    price_input_per_mtok: float = 4.0
    price_output_per_mtok: float = 20.0

    # Shows the "synthetic documents only" banner and lets the seeder run.
    demo_mode: bool = False

    max_upload_mb: int = 20
    max_pages: int = 10
    session_hours: int = 10
    cookie_secure: bool = True

    # Shared key for systems that send documents in or read approved records.
    integration_api_key: str = ""
    webhook_url: str = ""
    webhook_secret: str = ""

    job_max_attempts: int = 5
    job_lease_seconds: int = 900

    @model_validator(mode="after")
    def check_production(self):
        if self.integration_api_key and len(self.integration_api_key) < 24:
            raise ValueError("INTEGRATION_API_KEY must be at least 24 characters")
        if self.webhook_url and len(self.webhook_secret) < 24:
            raise ValueError("WEBHOOK_SECRET must be at least 24 characters when WEBHOOK_URL is set")
        if self.environment == "production":
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
            if self.webhook_url and not self.webhook_url.startswith("https://"):
                raise ValueError("WEBHOOK_URL must use https in production")
            if self.extractor == "rules" and not self.demo_mode:
                raise ValueError("EXTRACTOR=rules only reads the sample layouts; use claude in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
