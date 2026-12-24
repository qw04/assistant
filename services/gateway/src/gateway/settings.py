from pathlib import Path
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
    # Where images added to entries are kept, until S3 when the assistant is hosted.
    images_folder: Path = Path("data/images")
    # The built web app. Unset, the gateway serves only the API.
    web_folder: Path | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
