from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from assistant_reminders.timezones import TimeZoneName


class Settings(BaseSettings):
    """Read from environment variables (see .env.example). Parsed once at startup."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    # The same owner and time zone as the gateway (ADR 0004).
    owner_user_id: str = "me"
    owner_timezone: TimeZoneName = "Europe/London"
    poll_interval_seconds: float = Field(default=5.0, gt=0)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
