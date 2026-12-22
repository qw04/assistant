"""What the owner says happened to a block."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class Outcome(StrEnum):
    DONE = "done"
    NEED_MORE_TIME = "need_more_time"
    DIDNT_START = "didnt_start"  # what "missed" means: an unanswered block isn't missed


@dataclass(frozen=True)
class Answer:
    """`actual_minutes` is how long it really took, and None only if it didn't start."""

    outcome: Outcome
    actual_minutes: int | None

    def __post_init__(self) -> None:
        if self.outcome is Outcome.DIDNT_START:
            if self.actual_minutes is not None:
                raise ValueError("leave out actual_minutes if it didn't start")
        elif self.actual_minutes is None:
            raise ValueError("say how long it took in actual_minutes")


@dataclass(frozen=True)
class CheckIn(Answer):
    recorded_at: datetime
    change_number: int


@dataclass(frozen=True)
class RealTime:
    """How long one block really took, beside how long it was planned to."""

    block_id: UUID
    task_id: UUID
    title: str
    starts_at: datetime
    planned_minutes: int
    actual_minutes: int
    outcome: Outcome
