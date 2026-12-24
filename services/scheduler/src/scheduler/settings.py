from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from environment variables (see .env.example). Parsed once at startup."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    # Holds the password, when database_url doesn't.
    database_password_file: Path | None = None
    poll_interval_seconds: float = Field(default=5.0, gt=0)
    batch_size: int = Field(default=100, gt=0)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
