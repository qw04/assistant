from datetime import timedelta
from pathlib import Path
from typing import Literal, Self

from pydantic import AnyHttpUrl, Field, SecretStr, TypeAdapter, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ADDRESS = TypeAdapter(AnyHttpUrl)
_THIS_COMPUTER = ("localhost", "127.0.0.1")


class Settings(BaseSettings):
    """Read from environment variables (see .env.example). Parsed once at startup."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    # The id the first account gets, and so everything saved before there were accounts.
    owner_user_id: str = "me"
    # Where the app is opened, such as https://assistant.example. Nothing after the host.
    app_address: str = "http://localhost:8000"
    # From the app's registration with Google. Without them, nobody can sign in with Google.
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    # A sign-in ends this long after it began, however much it is used (ADR 0014).
    longest_sign_in_days: int = Field(default=90, ge=1, le=365)
    # Where images added to entries are kept, until S3 when the assistant is hosted.
    images_folder: Path = Path("data/images")
    # The built web app. Unset, the gateway serves only the API.
    web_folder: Path | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @property
    def longest_sign_in(self) -> timedelta:
        return timedelta(days=self.longest_sign_in_days)

    @field_validator("app_address")
    @classmethod
    def _as_an_origin(cls, value: str) -> str:
        """Written the way a browser writes the origin of a request."""
        url = _ADDRESS.validate_python(value)
        origin = str(url).rstrip("/")
        if url.path != "/" or url.query or url.fragment or url.username or url.password:
            raise ValueError("must be only https:// and a host, with a port if it needs one")
        if url.scheme != "https" and url.host not in _THIS_COMPUTER:
            raise ValueError("must start with https://, except on this computer")
        return origin

    @model_validator(mode="after")
    def _both_google_values(self) -> Self:
        if bool(self.google_client_id) != bool(self.google_client_secret.get_secret_value()):
            raise ValueError("set both GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET, or neither")
        return self
