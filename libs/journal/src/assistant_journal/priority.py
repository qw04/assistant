"""The priority add-on: how much an entry matters, set by the owner by hand."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict
from sqlalchemy import case

from assistant_journal.add_ons import AddOn


class PriorityLevel(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


class Priority(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: PriorityLevel


_RANKS = {PriorityLevel.LOW: 0, PriorityLevel.NORMAL: 1, PriorityLevel.HIGH: 2}

PRIORITY = AddOn(
    name="priority",
    fields=Priority,
    rank=lambda value: case(
        {level.value: rank for level, rank in _RANKS.items()}, value=value["level"].astext
    ),
)
