from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from environment variables (see .env.example). Parsed once at startup."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    api_token: SecretStr
    # Single-user for now (ADR 0004): every request acts as this user.
    owner_user_id: str = "me"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
