"""What a submitted day plan must respect, whoever or whatever made it.

`check` is a pure function. It reports every problem at once, so the caller can
fix them all in one go.
"""

from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from assistant_planner.commitments import Occurrence, clashes
from assistant_planner.lifecycle import TaskState, TaskStatus
from assistant_planner.rules import DayRules, PlanningRules, Span, Weekday


@dataclass(frozen=True)
class PlannedBlock:
    """A task's time in a day, whether saved already or only proposed."""

    task_id: UUID
    span: Span


@dataclass(frozen=True)
class OtherDayBlock:
    """A block in another day's plan. A change of time zone can bring it into this day."""

    id: UUID
    day: date
    title: str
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
    other_days: Sequence[OtherDayBlock],
    rules: DayRules,
    now: datetime,
) -> list[Problem]:
    """Everything wrong with `proposed` as the whole plan for one day.

    Of the blocks that overlap commitments, only the first `MAX_CLASHES` are there.

    `started` are the day's blocks that have begun, and `pinned` those the owner
    pinned. They must all be there, unchanged, so no other rule is checked for them,
    except that the others must leave a break around them. A pinned block that
    a commitment now overlaps is an exception: the plan is refused until the owner
    unpins it. `tasks` holds every task the owner ever had, `commitments` the fixed
    events that these blocks could overlap, and `other_days` the blocks of other days
    that they could be too close to.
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
                for message in _block_problems(
                    block, tasks.get(block.task_id), other_days, rules, now
                )
            ]
    movable = [index for index, block in enumerate(proposed) if block not in started]
    problems += [
        Problem(
            movable[place],
            f'must not overlap "{c.title}", '
            f"{rules.shown(c.span.start)} to {rules.shown(c.span.end)}",
        )
        for place, c in clashes([proposed[index].span for index in movable], commitments)
    ]
    return problems + _spacing_problems(proposed, fixed, rules.limits)


def broken_rules(
    blocks: Sequence[PlannedBlock],
    fixed: Collection[PlannedBlock],
    tasks: Mapping[UUID, TaskNeeds],
    other_days: Sequence[OtherDayBlock],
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
        for message in _rule_problems(block.span, tasks.get(block.task_id), other_days, rules)
    ]
    return problems + _spacing_problems(blocks, fixed, rules.limits)


def _block_problems(
    block: PlannedBlock,
    task: TaskNeeds | None,
    other_days: Sequence[OtherDayBlock],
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
    yield from _rule_problems(span, task, other_days, rules)


def _rule_problems(
    span: Span,
    task: TaskNeeds | None,
    other_days: Sequence[OtherDayBlock],
    rules: DayRules,
) -> Iterator[str]:
    hours, limits = rules.hours, rules.limits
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
    pause = timedelta(minutes=limits.break_minutes)
    for other in other_days:
        if span.overlaps(other.span) or (
            span.start - other.span.end < pause and other.span.start - span.end < pause
        ):
            yield (
                f'must be at least {limits.break_minutes} minutes from "{other.title}" in the plan '
                f"for {other.day}, {rules.shown(other.span.start)} to {rules.shown(other.span.end)}"
            )


def _spacing_problems(
    proposed: Sequence[PlannedBlock], fixed: Collection[PlannedBlock], rules: PlanningRules
) -> list[Problem]:
    """Each block too close to another, unless both are fixed: those can't be moved apart.

    If only the later one is fixed, the problem is about the one before it.
    """
    pause = timedelta(minutes=rules.break_minutes)
    in_order = sorted(
        ((i, b) for i, b in enumerate(proposed) if b.span.start < b.span.end),
        key=lambda item: item[1].span.start,
    )
    problems: list[Problem] = []
    # The latest end of all the blocks so far, not just the last one: a long block can cover
    # several. `movable` is the one that isn't fixed and ends last.
    latest_end = datetime.min.replace(tzinfo=UTC)
    movable: tuple[int, datetime] | None = None
    seen: set[PlannedBlock] = set()
    for index, block in in_order:
        if block in fixed and block not in seen:  # a second copy isn't the fixed one
            if movable and block.span.start - movable[1] < pause:
                problems.append(
                    Problem(
                        movable[0],
                        f"must end at least {rules.break_minutes} minutes before the next block",
                    )
                )
        else:
            if block.span.start - latest_end < pause:
                problems.append(
                    Problem(
                        index, f"must start at least {rules.break_minutes} minutes after a block"
                    )
                )
            if movable is None or block.span.end > movable[1]:
                movable = index, block.span.end
        latest_end = max(latest_end, block.span.end)
        seen.add(block)
    return problems
