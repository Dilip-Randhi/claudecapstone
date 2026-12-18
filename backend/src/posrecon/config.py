"""Typed application settings, read from environment variables (and a local ``.env`` file in development).

Secrets use ``SecretStr`` so they never appear in ``repr``/logs. The core library receives a ``Settings``
instance; it does not read the environment anywhere else. Spec: plan 7.3, 16.2; SQLite change: ADR-005.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration. Defaults are safe for local development."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "nonprod", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    timezone: str = "Asia/Kolkata"

    database_path: Path = Path("data/posrecon.db")
    sqlite_busy_timeout_ms: int = Field(default=5000, ge=0)

    incoming_dir: Path = Path("data/incoming")
    archive_dir: Path = Path("data/archive")
    finalise_lag_days: int = Field(default=2, ge=0)
    finalise_time: str = Field(default="06:00", pattern=r"^\d{2}:\d{2}$")

    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    cors_origins: str = "http://localhost:5173"

    jwt_signing_key: SecretStr = SecretStr("")
    jwt_access_token_minutes: int = Field(default=15, ge=1)
    # Seeded users (no user table exists, no migration is allowed yet): JSON list of
    # {"username", "password_hash" (bcrypt), "role": viewer|approver|admin}. Hashes only, never plain passwords.
    api_users: SecretStr = SecretStr("[]")

    anthropic_api_key: SecretStr = SecretStr("")
    explainer_model_quick: str = "claude-haiku-5-5"
    explainer_model_deep: str = "claude-sonnet-5-5"
    explainer_daily_budget_usd: int = Field(default=5, ge=0)

    alert_webhook_url: SecretStr = SecretStr("")

    @property
    def explainer_enabled(self) -> bool:
        """The explainer calls the Claude API only when a key is configured; otherwise fallbacks are used."""
        return bool(self.anthropic_api_key.get_secret_value())


def get_settings() -> Settings:
    """Build settings from the current environment."""
    return Settings()
