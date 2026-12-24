"""Fixed commitments, and when they happen."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from itertools import islice
from typing import TypedDict
from uuid import UUID
from zoneinfo import ZoneInfo

from assistant_planner.rules import Span

WEEK = timedelta(weeks=1)
# Imported calendars can put thousands of events in one day. An answer about a day gives
# this many with a time, as many that last all day, and this many overlaps with its blocks.
MAX_IN_DAY = 100
MAX_CLASHES = 100


class Repeat(StrEnum):
    WEEKLY = "weekly"


class CalendarSource(StrEnum):
    """Where an imported calendar comes from."""

    FILE = "file"
    LINK = "link"


class InvalidCommitmentError(ValueError):
    """What was asked for a commitment makes no sense, such as an end before its start."""


@dataclass(frozen=True)
class NewCommitment:
    """`id` is chosen by the caller, so adding the same commitment again is safe.

    `span` is the first time it happens. A weekly one can have a `last_day`: it happens
    on that day if it falls on it, and never after.
    """

    id: UUID
    title: str
    span: Span
    repeats: Repeat | None
    last_day: date | None


@dataclass(frozen=True)
class Commitment(NewCommitment):
    """`timezone` is the owner's when it was added or, if later, when it was made weekly.

    Its repeats keep to that clock even if the owner later chooses another. Of a weekly
    one, `skipped_days` are the days on that clock on which it would start but doesn't.
    """

    timezone: str
    skipped_days: Sequence[date]
    edited_at: datetime | None
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @property
    def first_day(self) -> date:
        return self.span.start.astimezone(ZoneInfo(self.timezone)).date()

    def matches(self, new: NewCommitment) -> bool:
        """Whether adding `new` would be a repeat of adding this one.

        The owner may have changed time zone in between, so that doesn't count. Once
        it was edited, only the id can tell.
        """
        if self.edited_at is not None:
            return self.id == new.id
        return (self.id, self.title, self.span, self.repeats, self.last_day) == (
            new.id,
            new.title,
            new.span,
            new.repeats,
            new.last_day,
        )


class CommitmentEdit(TypedDict, total=False):
    """What to change about a commitment. A key that is left out stays as it is."""

    title: str
    starts_at: datetime
    ends_at: datetime
    repeats: Repeat | None
    last_day: date | None


def edited(before: Commitment, edit: CommitmentEdit, timezone: str) -> Commitment:
    """The commitment with every week changed, or InvalidCommitmentError.

    One that becomes weekly keeps to the clock of `timezone`, the owner's now. One that
    stops being weekly loses its last day and skipped days. If the weekday changes, the
    same calendar weeks stay skipped.
    """
    repeats = edit.get("repeats", before.repeats)
    becomes_weekly = repeats is not None and before.repeats is None
    after = replace(
        before,
        title=edit.get("title", before.title),
        span=Span(edit.get("starts_at", before.span.start), edit.get("ends_at", before.span.end)),
        repeats=repeats,
        timezone=timezone if becomes_weekly else before.timezone,
        last_day=edit.get("last_day", before.last_day if repeats else None),
    )
    check_commitment(after, after.timezone)
    return replace(after, skipped_days=_moved_skips(before, after))


def _moved_skips(before: Commitment, after: Commitment) -> Sequence[date]:
    """The skipped days, each on the new weekday of the same Monday-to-Sunday week.

    So the same weeks stay skipped, however often it is moved.
    """
    if after.repeats is None:
        return []
    moved = timedelta(days=after.first_day.weekday() - before.first_day.weekday())
    return [day + moved for day in before.skipped_days]


def skipping(commitment: Commitment, day: date) -> Commitment:
    """The commitment without the week in which it starts on `day`.

    Raises InvalidCommitmentError if it doesn't happen then.
    """
    if day in commitment.skipped_days:
        return commitment
    if commitment.repeats is None:
        raise InvalidCommitmentError("only a commitment that repeats can skip a week")
    weeks, days_off = divmod(day - commitment.first_day, WEEK)
    ended = commitment.last_day is not None and day > commitment.last_day
    if weeks < 0 or days_off or ended:
        raise InvalidCommitmentError(f"it doesn't start on {day} in {commitment.timezone}")
    return replace(commitment, skipped_days=sorted([*commitment.skipped_days, day]))


def not_skipping(commitment: Commitment, day: date) -> Commitment:
    return replace(commitment, skipped_days=[d for d in commitment.skipped_days if d != day])


def check_commitment(new: NewCommitment, timezone: str) -> None:
    """Raise InvalidCommitmentError unless it makes sense on the clock of `timezone`."""
    if new.span.end <= new.span.start:
        raise InvalidCommitmentError("it must end after it starts")
    if new.repeats is None:
        if new.last_day is not None:
            raise InvalidCommitmentError("only a commitment that repeats can have a last_day")
        return
    if new.span.end - new.span.start > WEEK:
        raise InvalidCommitmentError("a weekly commitment must last at most a week")
    first_day = new.span.start.astimezone(ZoneInfo(timezone)).date()
    if new.last_day is not None and new.last_day < first_day:
        raise InvalidCommitmentError(
            f"its last day must not be before its first, {first_day} in {timezone}"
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


def clashes(
    spans: Sequence[Span], commitments: Iterable[Occurrence]
) -> list[tuple[int, Occurrence]]:
    """Each place in `spans` with a commitment that overlaps it, up to `MAX_CLASHES`."""
    if not spans:
        return []
    near = overlapping(spans[0].stretched_over(spans), commitments)
    # Plain comparisons, because there can be millions.
    found = (
        (place, commitment)
        for place, span in enumerate(spans)
        for commitment in near
        if commitment.span.start < span.end and span.start < commitment.span.end
    )
    return list(islice(found, MAX_CLASHES))


def first_of_day(happening: Sequence[Occurrence]) -> Sequence[Occurrence]:
    """Up to `MAX_IN_DAY` of them in the same order, leaving out imported ones first."""
    own_first = sorted(
        range(len(happening)), key=lambda place: happening[place].calendar_id is not None
    )
    return [happening[place] for place in sorted(own_first[:MAX_IN_DAY])]


def happening(within: Span, commitments: Iterable[Occurrence]) -> list[Occurrence]:
    """Those in `within`. One with no length at its very start counts too."""
    return [c for c in commitments if c.span.overlaps(within) or c.span.start == within.start]


def occurrences(commitment: Commitment, within: Span) -> list[Occurrence]:
    """Each time the commitment happens that overlaps `within`, in order."""
    spans = _spans(commitment, within)
    return overlapping(within, (Occurrence(commitment.id, commitment.title, s) for s in spans))


def _spans(commitment: Commitment, within: Span) -> list[Span]:
    match commitment.repeats:  # no fallback, so mypy asks for a case when a repeat is added
        case None:
            return [commitment.span]
        case Repeat.WEEKLY:
            return _weekly(commitment, within)


def _weekly(commitment: Commitment, within: Span) -> list[Span]:
    """The first time and its repeats around `within`, each lasting as long as the first.

    Weeks are counted on the commitment's own clock, so 09:00 stays 09:00 when the
    clocks change. They can shift a start a little, so this looks a week further each way.
    """
    first = commitment.span
    local = first.start.astimezone(ZoneInfo(commitment.timezone))
    earliest = max(0, (within.start - first.end) // WEEK)
    latest = (within.end - first.start) // WEEK + 1
    spans: list[Span] = []
    for week in range(earliest, latest + 1):
        shifted = local + week * WEEK
        if commitment.last_day is not None and shifted.date() > commitment.last_day:
            break
        if shifted.date() in commitment.skipped_days:
            continue
        # The first is as given, even in an hour that the clocks repeat.
        start = shifted.astimezone(UTC) if week else first.start
        spans.append(Span(start, start + (first.end - first.start)))
    return spans
