from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    secret_key: str
    access_token_minutes: int = 60
    log_level: str = "INFO"
    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""
    # public data sources (all free, no key)
    xbrl_filings_url: str = "https://filings.xbrl.org"
    ecb_base_url: str = "https://data-api.ecb.europa.eu/service/data"
    worldbank_base_url: str = "https://api.worldbank.org/v2"
    eurostat_base_url: str = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
    http_timeout_seconds: float = 120.0
    # monitoring: 0 disables the scheduled evaluation loop
    evaluation_interval_seconds: int = 0
    alert_webhook_url: str = ""
    webhook_timeout_seconds: float = 5.0
    # optional AI interpretation; disabled unless a provider is configured
    anthropic_api_key: str = ""
    anthropic_model: str = ""
    ollama_url: str = ""
    ollama_model: str = ""

    @field_validator("secret_key")
    @classmethod
    def _strong_secret(cls, v: str) -> str:
        if len(v) < 32 or "replace-with" in v:
            raise ValueError("SECRET_KEY must be >= 32 chars and not the placeholder")
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
