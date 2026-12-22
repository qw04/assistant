"""The limits a day plan keeps to."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class PlanningRules:
    """The starting values from the planner spec."""

    hours_start: time = time(9, 0)
    hours_end: time = time(21, 0)
    break_minutes: int = 10
    min_block_minutes: int = 25
    max_block_minutes: int = 90


@dataclass(frozen=True)
class Span:
    """From `start` up to but not including `end`. Both are UTC instants."""

    start: datetime
    end: datetime

    @property
    def minutes(self) -> int:
        return (self.end - self.start) // timedelta(minutes=1)

    def overlaps(self, other: Span) -> bool:
        return self.start < other.end and other.start < self.end


def whole_day(day: date, zone: ZoneInfo) -> Span:
    """Midnight to midnight in the owner's time zone."""
    midnight, next_midnight = (
        datetime.combine(d, time.min, zone).astimezone(UTC) for d in (day, day + timedelta(days=1))
    )
    return Span(midnight, next_midnight)


def planning_hours(day: date, rules: PlanningRules, zone: ZoneInfo) -> Span:
    """The day's planning hours, read in the owner's time zone.

    So 09:00 stays 09:00 when the clocks change.
    """
    return Span(
        datetime.combine(day, rules.hours_start, zone).astimezone(UTC),
        datetime.combine(day, rules.hours_end, zone).astimezone(UTC),
    )
