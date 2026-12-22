"""What a submitted day plan must respect, whoever or whatever made it.

`check` is a pure function. It reports every problem at once, so the caller can
fix them all in one go.
"""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from assistant_planner.commitments import Occurrence, overlapping
from assistant_planner.lifecycle import TaskState, TaskStatus
from assistant_planner.rules import PlanningRules, Span


@dataclass(frozen=True)
class PlannedBlock:
    """A task's time in a day, whether saved already or only proposed."""

    task_id: UUID
    span: Span


@dataclass(frozen=True)
class TaskNeeds:
    """How long a task takes, and how much of that no other day has. None is not known yet."""

    minutes: int | None
    unplanned_minutes: int | None
    state: TaskState

    def shortest_block(self, rules: PlanningRules) -> int:
        """Usually the rules' shortest, but a small task or remainder fits a block of its own."""
        return min(
            rules.min_block_minutes,
            self.unplanned_minutes or self.minutes or rules.min_block_minutes,
        )


@dataclass(frozen=True)
class Problem:
    """`index` is the proposed block it is about, or None for the plan as a whole."""

    index: int | None
    message: str


def check(
    proposed: Sequence[PlannedBlock],
    started: Sequence[PlannedBlock],
    pinned: Sequence[PlannedBlock],
    tasks: Mapping[UUID, TaskNeeds],
    commitments: Sequence[Occurrence],
    hours: Span,
    rules: PlanningRules,
    now: datetime,
) -> list[Problem]:
    """Everything wrong with `proposed` as the whole plan for one day.

    `started` are the day's blocks that have begun, and `pinned` those the owner
    pinned. They must all be there, unchanged, so apart from the breaks between
    blocks no other rule is checked for them. The exception is a pinned block that
    a commitment now overlaps: the plan is refused until the owner unpins it.
    `tasks` holds every task the owner ever had, and `commitments` the day's fixed
    events.
    """
    fixed = dict.fromkeys(pinned, "pinned") | dict.fromkeys(started, "that started")
    problems = [
        Problem(None, f"the block {why} at {block.span.start.isoformat()} must stay")
        for block, why in fixed.items()
        if block not in proposed
    ]
    for index, block in enumerate(proposed):
        if block not in fixed:
            problems += [
                Problem(index, message)
                for message in _block_problems(block, tasks.get(block.task_id), hours, rules, now)
            ]
        if block not in started:
            problems += [
                Problem(
                    index,
                    f'must not overlap "{c.title}", '
                    f"{c.span.start.isoformat()} to {c.span.end.isoformat()}",
                )
                for c in overlapping(block.span, commitments)
            ]
    return problems + _spacing_problems(proposed, rules)


def _block_problems(
    block: PlannedBlock,
    task: TaskNeeds | None,
    hours: Span,
    rules: PlanningRules,
    now: datetime,
) -> Iterator[str]:
    span = block.span
    if task is None:
        yield "task_id is not one of your tasks"
    elif task.state is not TaskStatus.OPEN:
        yield f"must be for an open task, and this one is {task.state}"
    elif task.minutes is None:
        yield "must be for a task with a duration, and this one has none yet"
    if span.end <= span.start:
        yield "must end after it starts"
        return
    if any(t.second or t.microsecond for t in (span.start, span.end)):
        yield "must start and end on a whole minute"
    if span.start < now:
        yield "must not start in the past"
    if span.start < hours.start or span.end > hours.end:
        yield (
            f"must be inside planning hours, {hours.start.isoformat()} to {hours.end.isoformat()}"
        )
    if span.minutes > rules.max_block_minutes:
        yield f"must be at most {rules.max_block_minutes} minutes long"
    if task is not None and span.minutes < task.shortest_block(rules):
        yield f"must be at least {task.shortest_block(rules)} minutes long"


def _spacing_problems(proposed: Sequence[PlannedBlock], rules: PlanningRules) -> list[Problem]:
    pause = timedelta(minutes=rules.break_minutes)
    in_order = sorted(
        ((i, b.span) for i, b in enumerate(proposed) if b.span.start < b.span.end),
        key=lambda item: item[1].start,
    )
    problems: list[Problem] = []
    latest_end: datetime | None = None  # not just the neighbour's: a long block can cover several
    for index, span in in_order:
        if latest_end is not None and span.start - latest_end < pause:
            problems.append(
                Problem(index, f"must start at least {rules.break_minutes} minutes after a block")
            )
        latest_end = max(latest_end or span.end, span.end)
    return problems
