"""What a submitted day plan must respect, whoever or whatever made it.

`check` is a pure function. It reports every problem at once, so the caller can
fix them all in one go.
"""

from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from assistant_planner.commitments import Occurrence, overlapping
from assistant_planner.lifecycle import TaskState, TaskStatus
from assistant_planner.rules import DayRules, PlanningRules, Span, Weekday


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
    rules: DayRules,
    now: datetime,
) -> list[Problem]:
    """Everything wrong with `proposed` as the whole plan for one day.

    `started` are the day's blocks that have begun, and `pinned` those the owner
    pinned. They must all be there, unchanged, so no other rule is checked for them,
    except that the others must leave a break around them. A pinned block that
    a commitment now overlaps is an exception: the plan is refused until the owner
    unpins it. `tasks` holds every task the owner ever had, and `commitments` the
    fixed events that these blocks could overlap.
    """
    fixed = dict.fromkeys(pinned, "pinned") | dict.fromkeys(started, "that started")
    problems = [
        Problem(None, f"the block {why} at {rules.shown(block.span.start)} must stay")
        for block, why in fixed.items()
        if block not in proposed
    ]
    for index, block in enumerate(proposed):
        if block not in fixed:
            problems += [
                Problem(index, message)
                for message in _block_problems(block, tasks.get(block.task_id), rules, now)
            ]
        if block not in started:
            problems += [
                Problem(
                    index,
                    f'must not overlap "{c.title}", '
                    f"{rules.shown(c.span.start)} to {rules.shown(c.span.end)}",
                )
                for c in overlapping(block.span, commitments)
            ]
    return problems + _spacing_problems(proposed, fixed, rules.rules)


def broken_rules(
    blocks: Sequence[PlannedBlock],
    fixed: Collection[PlannedBlock],
    tasks: Mapping[UUID, TaskNeeds],
    rules: DayRules,
) -> list[Problem]:
    """Which of the owner's rules a saved plan no longer keeps to.

    These are the problems with planning hours, block lengths and breaks that `check`
    would find if the plan was submitted again, so `fixed` ones are left out here too.
    """
    problems = [
        Problem(index, message)
        for index, block in enumerate(blocks)
        if block not in fixed
        for message in _rule_problems(block.span, tasks.get(block.task_id), rules)
    ]
    return problems + _spacing_problems(blocks, fixed, rules.rules)


def _block_problems(
    block: PlannedBlock,
    task: TaskNeeds | None,
    rules: DayRules,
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
    yield from _rule_problems(span, task, rules)


def _rule_problems(span: Span, task: TaskNeeds | None, rules: DayRules) -> Iterator[str]:
    hours, limits = rules.hours, rules.rules
    if hours is None:
        weekday = Weekday.of(rules.day).title()
        yield f"must be on a day with planning hours, and {weekday} has none"
    elif span.start < hours.start or span.end > hours.end:
        yield (
            f"must be inside planning hours, {rules.shown(hours.start)} to {rules.shown(hours.end)}"
        )
    if span.minutes > limits.max_block_minutes:
        yield f"must be at most {limits.max_block_minutes} minutes long"
    if task is not None and span.minutes < task.shortest_block(limits):
        yield f"must be at least {task.shortest_block(limits)} minutes long"


def _spacing_problems(
    proposed: Sequence[PlannedBlock], fixed: Collection[PlannedBlock], rules: PlanningRules
) -> list[Problem]:
    """Each block too soon after another, unless both are fixed: those can't be moved apart."""
    pause = timedelta(minutes=rules.break_minutes)
    in_order = sorted(
        ((i, b) for i, b in enumerate(proposed) if b.span.start < b.span.end),
        key=lambda item: item[1].span.start,
    )
    problems: list[Problem] = []
    # Of all the blocks so far, not just the last one: a long block can cover several.
    latest_end = latest_movable_end = datetime.min.replace(tzinfo=UTC)
    for index, block in in_order:
        before = latest_movable_end if block in fixed else latest_end
        if block.span.start - before < pause:
            problems.append(
                Problem(index, f"must start at least {rules.break_minutes} minutes after a block")
            )
        latest_end = max(latest_end, block.span.end)
        if block not in fixed:
            latest_movable_end = max(latest_movable_end, block.span.end)
    return problems
