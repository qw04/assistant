"""What an add-on is: extra fields for entries, and a way to sort by them.

An add-on only describes its fields. `AddOnStore` saves them under its name, apart from
the entry and from other add-ons, so it has no way to change either.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy import SQLColumnExpression


@dataclass(frozen=True)
class AddOn[Fields: BaseModel]:
    """`name` is saved with every value, so never change it."""

    name: str
    fields: type[Fields]
    rank: Callable[[SQLColumnExpression[Any]], SQLColumnExpression[int]]
    """Works out, from the saved fields, where an entry is sorted. Higher comes first.

    It must be 0 or more: entries without a value come last.
    """


@dataclass(frozen=True)
class AddOnSwitch:
    """Whether the owner has an add-on turned on. Each one is on until they turn it off."""

    name: str
    on: bool


class UnknownAddOnError(Exception):
    pass


class AddOnOffError(Exception):
    """The owner turned the add-on off."""
