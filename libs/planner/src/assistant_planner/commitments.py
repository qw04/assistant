"""Fixed commitments, and when they happen."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from uuid import UUID
from zoneinfo import ZoneInfo

from assistant_planner.rules import Span

WEEK = timedelta(weeks=1)


class Repeat(StrEnum):
    WEEKLY = "weekly"


@dataclass(frozen=True)
class NewCommitment:
    """`id` is chosen by the caller, so adding the same commitment again is safe.

    `span` is the first time it happens. `timezone` decides when it repeats.
    """

    id: UUID
    title: str
    span: Span
    timezone: str
    repeats: Repeat | None


@dataclass(frozen=True)
class Commitment(NewCommitment):
    created_at: datetime
    change_number: int
    deleted_at: datetime | None


@dataclass(frozen=True)
class Occurrence:
    """One time a commitment happens."""

    commitment_id: UUID
    title: str
    span: Span


def occurrences(commitment: Commitment, within: Span) -> Iterator[Occurrence]:
    """Each time the commitment happens that overlaps `within`, in order.

    Weeks are counted on the clock of the commitment's own time zone, so 09:00
    stays 09:00 when the clocks change. Each one lasts as long as the first.
    """
    first = commitment.span
    length = first.end - first.start
    weeks = range(1)
    if commitment.repeats is Repeat.WEEKLY:
        # The clocks can move a week's start a little, so look one week further each way.
        earliest = (within.start - first.end) // WEEK
        latest = (within.end - first.start) // WEEK + 1
        weeks = range(max(0, earliest), latest + 1)
    local = first.start.astimezone(ZoneInfo(commitment.timezone))
    for week in weeks:
        # Adding to a local time keeps the time on the clock. `fold` says which of two
        # equal times was meant when the clocks go back, and adding forgets it.
        start = (local + week * WEEK).replace(fold=local.fold).astimezone(UTC)
        span = Span(start, start + length)
        if span.overlaps(within):
            yield Occurrence(commitment.id, commitment.title, span)
