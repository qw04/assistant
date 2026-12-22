"""The placing rules: worked examples, then promises checked on generated days."""

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from assistant_planner.placing import PlacedBlock, PlanningRules, Span, TaskToPlace, place

LONDON = ZoneInfo("Europe/London")
RULES = PlanningRules()  # 09:00 to 21:00, 10-minute breaks, blocks of 25 to 90 minutes, 7 days
EARLY = datetime(2027, 1, 9, 6, 0, tzinfo=UTC)  # a Saturday, before planning hours


def task(number: int, minutes: int) -> TaskToPlace:
    return TaskToPlace(id=UUID(int=number), minutes=minutes)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 1, day, hour, minute, tzinfo=UTC)


def times(blocks: list[PlacedBlock]) -> list[tuple[int, str, str]]:
    """(task number, start, end) in London time, for reading in a failure."""
    return [
        (
            b.task_id.int,
            f"{b.span.start.astimezone(LONDON):%d %H:%M}",
            f"{b.span.end.astimezone(LONDON):%d %H:%M}",
        )
        for b in blocks
    ]


def test_a_task_takes_the_start_of_planning_hours() -> None:
    assert times(place([task(1, 60)], [], RULES, LONDON, EARLY)) == [(1, "09 09:00", "09 10:00")]


def test_tasks_follow_each_other_with_a_break() -> None:
    placed = place([task(1, 60), task(2, 30)], [], RULES, LONDON, EARLY)
    assert times(placed) == [(1, "09 09:00", "09 10:00"), (2, "09 10:10", "09 10:40")]


def test_a_long_task_is_split_and_no_piece_is_too_short() -> None:
    # 90 + 10 would leave a 10-minute block, so the first block gives some up.
    assert times(place([task(1, 100)], [], RULES, LONDON, EARLY)) == [
        (1, "09 09:00", "09 10:15"),
        (1, "09 10:25", "09 10:50"),
    ]


def test_a_task_shorter_than_the_shortest_block_keeps_its_own_length() -> None:
    assert times(place([task(1, 5)], [], RULES, LONDON, EARLY)) == [(1, "09 09:00", "09 09:05")]


def test_new_blocks_go_around_the_ones_already_planned() -> None:
    kept = [Span(at(9, 10), at(9, 11))]
    # 09:00 to 09:50 is free, then the kept block with a break on each side.
    placed = place([task(1, 60), task(2, 25)], kept, RULES, LONDON, EARLY)
    assert times(placed) == [
        (1, "09 09:00", "09 09:35"),
        (1, "09 11:10", "09 11:35"),
        (2, "09 11:45", "09 12:10"),
    ]


def test_nothing_is_planned_in_the_past_or_mid_minute() -> None:
    now = datetime(2027, 1, 9, 14, 3, 27, tzinfo=UTC)
    assert times(place([task(1, 60)], [], RULES, LONDON, now)) == [(1, "09 14:04", "09 15:04")]


def test_a_block_that_has_just_ended_still_gets_its_break() -> None:
    kept = [Span(at(9, 9), at(9, 10))]
    assert times(place([task(1, 30)], kept, RULES, LONDON, at(9, 10, 2))) == [
        (1, "09 10:10", "09 10:40")
    ]


def test_after_planning_hours_the_next_day_is_used() -> None:
    assert times(place([task(1, 60)], [], RULES, LONDON, at(9, 20, 50))) == [
        (1, "10 09:00", "10 10:00")
    ]


def test_nine_oclock_stays_nine_oclock_when_the_clocks_change() -> None:
    evening_before = datetime(2027, 3, 27, 22, 0, tzinfo=UTC)
    [block] = place([task(1, 60)], [], RULES, LONDON, evening_before)
    assert block.day == date(2027, 3, 28)
    assert block.span.start == datetime(2027, 3, 28, 8, 0, tzinfo=UTC)  # 09:00 BST


def test_what_does_not_fit_in_seven_days_is_left_out() -> None:
    placed = place([task(1, 6000)], [], RULES, LONDON, EARLY)
    assert {b.day.day for b in placed} == set(range(9, 16))
    # Each 12-hour day holds seven 90-minute blocks, six breaks and a last 20 minutes of nothing.
    assert planned_minutes(placed) == {1: 7 * 7 * 90}


def test_block_lengths_that_could_strand_a_task_are_refused() -> None:
    # With blocks of 25 to 30 minutes, a 49-minute task fits neither one block nor two.
    with pytest.raises(ValueError, match="longest block"):
        PlanningRules(min_block_minutes=25, max_block_minutes=30)


def planned_minutes(blocks: list[PlacedBlock]) -> dict[int, int]:
    totals: dict[int, int] = {}
    for b in blocks:
        minutes = int((b.span.end - b.span.start).total_seconds() // 60)
        totals[b.task_id.int] = totals.get(b.task_id.int, 0) + minutes
    return totals


# Generated days


@dataclass(frozen=True)
class Day:
    """Everything `place` is given."""

    tasks: list[TaskToPlace]
    kept: list[Span]
    rules: PlanningRules
    zone: ZoneInfo
    now: datetime

    def plan(self) -> list[PlacedBlock]:
        return place(self.tasks, self.kept, self.rules, self.zone, self.now)


@st.composite
def days(draw: st.DrawFn) -> Day:
    # Any time in 2027, so some weeks contain a clock change.
    around = draw(st.sampled_from([datetime(2027, m, 14, tzinfo=UTC) for m in range(1, 13)]))
    now = around + timedelta(seconds=draw(st.integers(0, 30 * 86400)))
    kept = []
    for _ in range(draw(st.integers(0, 12))):
        start = now + timedelta(minutes=draw(st.integers(-120, 8 * 1440)))
        kept.append(Span(start, start + timedelta(minutes=draw(st.integers(1, 300)))))
    opens = draw(st.integers(4, 20))
    return Day(
        tasks=[
            TaskToPlace(id=UUID(int=n), minutes=minutes)
            for n, minutes in enumerate(draw(st.lists(st.integers(1, 1500), max_size=8)))
        ],
        kept=kept,
        rules=PlanningRules(
            hours_start=time(opens), hours_end=time(draw(st.integers(opens + 1, 23)))
        ),
        zone=ZoneInfo(draw(st.sampled_from(["Europe/London", "Asia/Kolkata", "America/New_York"]))),
        now=now,
    )


BREAK = timedelta(minutes=10)


@given(days())
def test_blocks_never_overlap_and_always_leave_a_break(day: Day) -> None:
    placed = [b.span for b in day.plan()]
    for i, block in enumerate(placed):
        for other in placed[:i] + day.kept:
            assert block.end + BREAK <= other.start or other.end + BREAK <= block.start


@given(days())
def test_blocks_stay_inside_planning_hours_and_in_the_future(day: Day) -> None:
    today = day.now.astimezone(day.zone).date()
    for block in day.plan():
        start, end = (t.astimezone(day.zone) for t in (block.span.start, block.span.end))
        assert start.date() == end.date() == block.day
        assert day.rules.hours_start <= start.time() < end.time() <= day.rules.hours_end
        assert block.span.start >= day.now
        assert today <= block.day < today + timedelta(days=7)


@given(days())
def test_the_same_inputs_give_the_same_plan(day: Day) -> None:
    shuffled = replace(day, kept=day.kept[::-1])  # the order of kept blocks means nothing
    assert day.plan() == day.plan() == shuffled.plan()


@given(days())
def test_every_task_gets_its_time_or_there_is_no_room_left(day: Day) -> None:
    placed = day.plan()
    done = planned_minutes(placed)
    left = []
    for t in day.tasks:
        remaining = t.minutes - done.get(t.id.int, 0)
        assert remaining >= 0
        if remaining:
            left.append(TaskToPlace(t.id, remaining))
        for b in placed:
            if b.task_id == t.id:
                minutes = (b.span.end - b.span.start) // timedelta(minutes=1)
                assert min(t.minutes, 25) <= minutes <= 90
    again = replace(day, tasks=left, kept=day.kept + [b.span for b in placed])
    assert again.plan() == []
