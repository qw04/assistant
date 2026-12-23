"""The priority add-on: how much an entry matters, set by the owner by hand."""

from pydantic import BaseModel, ConfigDict
from sqlalchemy import case

from assistant_journal.add_ons import AddOn
from assistant_journal.models import Importance


class Priority(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: Importance


_RANKS = {Importance.LOW: 0, Importance.NORMAL: 1, Importance.HIGH: 2}

PRIORITY = AddOn(
    name="priority",
    fields=Priority,
    rank=lambda value: case(
        {level.value: rank for level, rank in _RANKS.items()}, value=value["level"].astext
    ),
)
