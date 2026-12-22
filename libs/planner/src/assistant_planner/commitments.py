"""Fixed commitments, and when they happen."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from uuid import UUID
from zoneinfo import ZoneInfo

from assistant_planner.rules import Span

WEEK = timedelta(weeks=1)


class Repeat(StrEnum):
    WEEKLY = "weekly"


class CalendarSource(StrEnum):
    """Where an imported calendar comes from."""

    FILE = "file"
    LINK = "link"


@dataclass(frozen=True)
class NewCommitment:
    """`id` is chosen by the caller, so adding the same commitment again is safe.

    `span` is the first time it happens.
    """

    id: UUID
    title: str
    span: Span
    repeats: Repeat | None


@dataclass(frozen=True)
class Commitment(NewCommitment):
    """`timezone` is the owner's when it was added.

    Its repeats keep to that clock even if the owner later chooses another.
    """

    timezone: str
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    def matches(self, new: NewCommitment) -> bool:
        """Whether adding `new` would be a repeat of adding this one.

        The owner may have changed time zone in between, so that doesn't count.
        """
        return (self.id, self.title, self.span, self.repeats) == (
            new.id,
            new.title,
            new.span,
            new.repeats,
        )


@dataclass(frozen=True)
class Occurrence:
    """One time a commitment happens.

    An imported one has its `calendar_id`, and each date has its own `commitment_id`.
    """

    commitment_id: UUID
    title: str
    span: Span
    calendar_id: UUID | None = None


@dataclass(frozen=True)
class AllDayEvent:
    """Whole days from an imported calendar, `last_day` included. It blocks no time."""

    id: UUID
    calendar_id: UUID
    title: str
    first_day: date
    last_day: date


def overlapping(span: Span, commitments: Iterable[Occurrence]) -> list[Occurrence]:
    return [commitment for commitment in commitments if commitment.span.overlaps(span)]


def occurrences(commitment: Commitment, within: Span) -> list[Occurrence]:
    """Each time the commitment happens that overlaps `within`, in order."""
    spans = _spans(commitment, within)
    return overlapping(within, (Occurrence(commitment.id, commitment.title, s) for s in spans))


def _spans(commitment: Commitment, within: Span) -> list[Span]:
    match commitment.repeats:  # no fallback, so mypy asks for a case when a repeat is added
        case None:
            return [commitment.span]
        case Repeat.WEEKLY:
            return _weekly(commitment.span, ZoneInfo(commitment.timezone), within)


def _weekly(first: Span, zone: ZoneInfo, within: Span) -> list[Span]:
    """`first` and its repeats around `within`, each lasting as long as the first.

    Weeks are counted on the zone's clock, so 09:00 stays 09:00 when the clocks
    change. They can shift a start a little, so this looks a week further each way.
    """
    earliest = max(0, (within.start - first.end) // WEEK)
    latest = (within.end - first.start) // WEEK + 1
    local = first.start.astimezone(zone)
    starts = [(local + week * WEEK).astimezone(UTC) for week in range(earliest, latest + 1)]
    if earliest == 0 and starts:
        starts[0] = first.start  # as given, even in an hour that the clocks repeat
    return [Span(start, start + (first.end - first.start)) for start in starts]
