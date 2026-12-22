"""The limits a day plan keeps to."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class PlanningRules:
    """The starting values from the planner spec."""

    hours_start: time = time(9, 0)
    hours_end: time = time(21, 0)
    break_minutes: int = 10


@dataclass(frozen=True)
class Span:
    """From `start` up to but not including `end`. Both are UTC instants."""

    start: datetime
    end: datetime


def planning_hours(day: date, rules: PlanningRules, zone: ZoneInfo) -> Span:
    """The day's planning hours, read in the owner's time zone.

    So 09:00 stays 09:00 when the clocks change.
    """
    return Span(
        datetime.combine(day, rules.hours_start, zone).astimezone(UTC),
        datetime.combine(day, rules.hours_end, zone).astimezone(UTC),
    )
