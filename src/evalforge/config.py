"""Runtime settings loaded from environment variables (prefix ``EVALFORGE_``)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EVALFORGE_", env_file=None, extra="ignore")

    # Storage
    home: Path = Field(default=Path(".evalforge"), description="Local state directory")
    database_url: str | None = Field(
        default=None, description="SQLAlchemy URL. Defaults to SQLite inside `home`."
    )

    # Server / API security
    auth_mode: Literal["api_key", "disabled"] = "api_key"
    admin_api_key: str | None = Field(default=None, repr=False)
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    rate_limit_per_minute: int = 240
    max_request_bytes: int = 10 * 1024 * 1024
    demo_mode: bool = False

    # Execution limits
    default_concurrency: int = 4
    max_concurrency: int = 32
    default_timeout_s: float = 60.0
    max_dataset_cases: int = 50_000
    max_case_bytes: int = 256 * 1024
    max_pending_jobs: int = 100

    # Privacy / retention
    store_raw_io: bool = True
    retention_days: int | None = None

    # Security lab
    security_max_requests_per_scan: int = 500

    log_level: str = "INFO"
    json_logs: bool = True

    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        self.home.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(self.home / 'evalforge.db').resolve()}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
