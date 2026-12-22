"""Where each task goes in the day (ADR 0006).

`place` is a pure function: the same inputs always give the same blocks. Tasks
are placed in the order given. Each one takes the earliest free time that fits,
split into several blocks when it is longer than one block or one gap.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

_MINUTE = timedelta(minutes=1)


@dataclass(frozen=True)
class PlanningRules:
    """The starting values from the planner spec."""

    hours_start: time = time(9, 0)
    hours_end: time = time(21, 0)
    break_minutes: int = 10
    min_block_minutes: int = 25
    max_block_minutes: int = 90
    days_ahead: int = 7

    def __post_init__(self) -> None:
        if self.max_block_minutes < 2 * self.min_block_minutes - 1:
            raise ValueError(
                "the longest block must be about twice the shortest, or some tasks fit no blocks"
            )


@dataclass(frozen=True)
class Span:
    """From `start` up to but not including `end`. Both are UTC instants."""

    start: datetime
    end: datetime


@dataclass(frozen=True)
class TaskToPlace:
    id: UUID
    minutes: int


@dataclass(frozen=True)
class PlacedBlock:
    task_id: UUID
    day: date
    span: Span


@dataclass(frozen=True)
class _Gap:
    day: date
    start: datetime
    minutes: int


def place(
    tasks: Sequence[TaskToPlace],
    kept: Sequence[Span],
    rules: PlanningRules,
    zone: ZoneInfo,
    now: datetime,
) -> list[PlacedBlock]:
    """Blocks for `tasks`, from `now` to the end of the last planned day.

    `kept` is time already given to other blocks. New blocks leave a break on
    both sides of it. Whatever doesn't fit in these days is left out, so a
    task's blocks can add up to less than its minutes.
    """
    windows = list(_windows(rules, zone, now))
    pause = timedelta(minutes=rules.break_minutes)
    taken = list(kept)
    placed: list[PlacedBlock] = []
    for task in tasks:
        left = task.minutes
        while left > 0:
            block = _next_block(task.id, left, _gaps(windows, taken, pause), rules)
            if block is None:
                break
            placed.append(block)
            taken.append(block.span)
            left -= (block.span.end - block.span.start) // _MINUTE
    return placed


def _windows(rules: PlanningRules, zone: ZoneInfo, now: datetime) -> Iterator[tuple[date, Span]]:
    """The planning hours still to come on each day, as instants.

    Hours are read in the owner's time zone day by day, so 09:00 stays 09:00
    when the clocks change.
    """
    earliest = _next_whole_minute(now.astimezone(UTC))
    today = now.astimezone(zone).date()
    for offset in range(rules.days_ahead):
        day = today + timedelta(days=offset)
        start = datetime.combine(day, rules.hours_start, zone).astimezone(UTC)
        end = datetime.combine(day, rules.hours_end, zone).astimezone(UTC)
        yield day, Span(max(start, earliest), end)


def _next_whole_minute(instant: datetime) -> datetime:
    floor = instant.replace(second=0, microsecond=0)
    return floor if floor == instant else floor + _MINUTE


def _gaps(
    windows: Sequence[tuple[date, Span]], taken: Sequence[Span], pause: timedelta
) -> Iterator[_Gap]:
    """Free time in the windows, earliest first, with a break around everything taken."""
    in_order = sorted(taken, key=lambda span: span.start)
    for day, window in windows:
        start = window.start
        for span in in_order:
            if span.end + pause <= start:
                continue
            if span.start - pause >= window.end:
                break
            if span.start - pause > start:
                yield _Gap(day, start, (span.start - pause - start) // _MINUTE)
            start = span.end + pause
        if start < window.end:
            yield _Gap(day, start, (window.end - start) // _MINUTE)


def _next_block(
    task_id: UUID, left: int, gaps: Iterator[_Gap], rules: PlanningRules
) -> PlacedBlock | None:
    for gap in gaps:
        minutes = _block_minutes(left, gap.minutes, rules)
        if minutes is not None:
            end = gap.start + timedelta(minutes=minutes)
            return PlacedBlock(task_id, gap.day, Span(gap.start, end))
    return None


def _block_minutes(left: int, available: int, rules: PlanningRules) -> int | None:
    """How much of a task's `left` minutes to put in a gap, or None to skip the gap.

    Never leaves a remainder too short for a block of its own.
    """
    minutes = min(left, available, rules.max_block_minutes)
    if 0 < left - minutes < rules.min_block_minutes:
        minutes = left - rules.min_block_minutes
    return minutes if minutes >= min(left, rules.min_block_minutes) else None
