"""What a submitted day plan must respect, whoever or whatever made it.

`check` is a pure function. It reports every problem at once, so the caller can
fix them all in one go.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise
from uuid import UUID

from assistant_planner.rules import PlanningRules, Span

_MINUTE = timedelta(minutes=1)


@dataclass(frozen=True)
class ProposedBlock:
    task_id: UUID
    span: Span


@dataclass(frozen=True)
class Problem:
    """`index` is the proposed block it is about, or None for the plan as a whole."""

    index: int | None
    message: str


def check(
    proposed: Sequence[ProposedBlock],
    started: Sequence[ProposedBlock],
    minutes_left: Mapping[UUID, int],
    hours: Span,
    rules: PlanningRules,
    now: datetime,
) -> list[Problem]:
    """Everything wrong with `proposed` as the whole plan for one day.

    `started` are the day's blocks that have begun: they must all be there,
    unchanged. `minutes_left` holds each of the owner's tasks, with the time it
    still needs once its blocks on other days are counted.
    """
    problems = [
        Problem(None, f"the block that started at {block.span.start.isoformat()} must stay")
        for block in started
        if block not in proposed
    ]
    asked: dict[UUID, int] = {}
    for index, block in enumerate(proposed):
        start, end = block.span.start, block.span.end
        if end <= start:
            problems.append(Problem(index, "must end after it starts"))
            continue
        if start.second or start.microsecond or (end - start) % _MINUTE:
            problems.append(Problem(index, "must start and end on a whole minute"))
        if block.task_id not in minutes_left:
            problems.append(Problem(index, "task_id is not one of your tasks"))
        else:
            asked[block.task_id] = asked.get(block.task_id, 0) + (end - start) // _MINUTE
        if block in started:
            continue
        if start < now:
            problems.append(Problem(index, "must not start in the past"))
        if start < hours.start or end > hours.end:
            problems.append(
                Problem(
                    index,
                    "must be inside planning hours, "
                    f"{hours.start.isoformat()} to {hours.end.isoformat()}",
                )
            )
    problems += [
        Problem(None, f"task {task_id} gets {minutes} minutes but needs {minutes_left[task_id]}")
        for task_id, minutes in asked.items()
        if minutes > minutes_left[task_id]
    ]
    in_order = sorted(enumerate(proposed), key=lambda item: item[1].span.start)
    pause = timedelta(minutes=rules.break_minutes)
    for (_, earlier), (index, later) in pairwise(in_order):
        if later.span.start < earlier.span.end + pause:
            problems.append(
                Problem(index, f"must start at least {rules.break_minutes} minutes after a block")
            )
    return problems
