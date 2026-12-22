"""What the day plans don't cover for a task.

These are facts about the plans as they stand. Nothing here suggests a time, or
which task goes first.
"""

from datetime import datetime, timedelta
from enum import StrEnum


class AttentionReason(StrEnum):
    NO_DURATION = "no_duration"
    NO_TIME = "no_time"
    TOO_LITTLE_TIME = "too_little_time"
    MISSES_DEADLINE = "misses_deadline"


def reasons_for(
    *,
    duration_minutes: int | None,
    deadline: datetime | None,
    planned: timedelta,
    planned_by_deadline: timedelta,
    now: datetime,
) -> list[AttentionReason]:
    """Why an open task needs attention; empty when the plans cover it.

    `planned` is all its time in the current day plans, past blocks included, and
    `planned_by_deadline` the part of that before the deadline. A task with no
    duration misses its deadline only once that has passed: before then nobody
    knows how much time would be enough.
    """
    needed = None if duration_minutes is None else timedelta(minutes=duration_minutes)
    reasons: list[AttentionReason] = []
    if needed is None:
        reasons.append(AttentionReason.NO_DURATION)
    elif not planned:
        reasons.append(AttentionReason.NO_TIME)
    elif planned < needed:
        reasons.append(AttentionReason.TOO_LITTLE_TIME)
    if deadline is not None and (
        deadline < now or (needed is not None and planned_by_deadline < needed)
    ):
        reasons.append(AttentionReason.MISSES_DEADLINE)
    return reasons
