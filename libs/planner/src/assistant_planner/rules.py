"""The limits a day plan keeps to."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo


class Weekday(StrEnum):
    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"

    @classmethod
    def of(cls, day: date) -> Weekday:
        return list(cls)[day.weekday()]


class InvalidRulesError(ValueError):
    """These planning rules don't make sense together."""


@dataclass(frozen=True)
class Hours:
    """Planning hours of a weekday, on the owner's clock."""

    start: time = time(9, 0)
    end: time = time(21, 0)

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise InvalidRulesError("planning hours must end after they start")


@dataclass(frozen=True)
class PlanningRules:
    """The owner's limits. The defaults are the starting values from the planner spec.

    `hours` has every weekday; None means that nothing is planned on it.
    """

    hours: Mapping[Weekday, Hours | None] = field(
        default_factory=lambda: dict.fromkeys(Weekday, Hours())
    )
    break_minutes: int = 10
    min_block_minutes: int = 25
    max_block_minutes: int = 90

    def __post_init__(self) -> None:
        if self.min_block_minutes > self.max_block_minutes:
            raise InvalidRulesError(
                f"the shortest block ({self.min_block_minutes} minutes) must not be longer than "
                f"the longest ({self.max_block_minutes} minutes)"
            )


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

    def stretched_over(self, others: Iterable[Span]) -> Span:
        """The shortest span that holds this one and the others."""
        spans = [self, *others]
        return Span(min(s.start for s in spans), max(s.end for s in spans))


def whole_day(day: date, zone: ZoneInfo) -> Span:
    """Midnight to midnight in the owner's time zone."""
    midnight, next_midnight = (
        datetime.combine(d, time.min, zone).astimezone(UTC) for d in (day, day + timedelta(days=1))
    )
    return Span(midnight, next_midnight)


def whole_days(first_day: date, last_day: date, zone: ZoneInfo) -> Mapping[date, Span]:
    """Each day from the first to the last, both included."""
    count = (last_day - first_day).days + 1
    days = [first_day + timedelta(days=n) for n in range(count)]
    return {day: whole_day(day, zone) for day in days}


@dataclass(frozen=True)
class DayRules:
    """The owner's rules, as they apply to one day in their time zone."""

    day: date
    limits: PlanningRules
    zone: ZoneInfo

    @property
    def hours(self) -> Span | None:
        """The day's planning hours, or None if its weekday has none.

        They are read on the owner's clock, so 09:00 stays 09:00 when the clocks change.
        """
        hours = self.limits.hours[Weekday.of(self.day)]
        if hours is None:
            return None
        return Span(
            datetime.combine(self.day, hours.start, self.zone).astimezone(UTC),
            datetime.combine(self.day, hours.end, self.zone).astimezone(UTC),
        )

    def shown(self, moment: datetime) -> str:
        """The moment as the owner sees it."""
        return moment.astimezone(self.zone).isoformat()
