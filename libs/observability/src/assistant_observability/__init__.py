"""Logging (and later tracing) set up the same way in every service."""

from assistant_observability.errors import kinds_of_error
from assistant_observability.logging import configure_logging

__all__ = ["configure_logging", "kinds_of_error"]
