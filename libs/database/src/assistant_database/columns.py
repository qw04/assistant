"""Column types the domain libraries share."""

from enum import StrEnum

from sqlalchemy import Enum


def text_enum(values: type[StrEnum], name: str) -> Enum:
    """Stored as text with a check constraint, not as a Postgres enum type."""
    return Enum(
        values,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda e: [m.value for m in e],
    )
