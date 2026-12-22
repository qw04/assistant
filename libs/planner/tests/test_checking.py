"""The checks on a submitted plan, tried on generated days."""

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from itertools import combinations
from uuid import UUID
from zoneinfo import ZoneInfo

from hypothesis import assume, given
from hypothesis import strategies as st

from assistant_planner.checking import PlannedBlock, TaskNeeds, check
from assistant_planner.commitments import Occurrence
from assistant_planner.lifecycle import TaskStatus
from assistant_planner.rules import PlanningRules, Span, planning_hours

RULES = PlanningRules()  # 09:00 to 21:00, 10-minute breaks, blocks of 25 to 90 minutes
HOURS = planning_hours(date(2027, 1, 9), RULES, ZoneInfo("Europe/London"))
MIDNIGHT = datetime(2027, 1, 9, tzinfo=UTC)
TASK = UUID(int=1)
TASKS = {TASK: TaskNeeds(minutes=600, unplanned_minutes=600, state=TaskStatus.OPEN)}


def block(start: int, length: int, task: UUID = TASK) -> PlannedBlock:
    """`start` is in minutes after midnight; London is on UTC in January."""
    begin = MIDNIGHT + timedelta(minutes=start)
    return PlannedBlock(task, Span(begin, begin + timedelta(minutes=length)))


def accepted(
    blocks: list[PlannedBlock],
    now: datetime = MIDNIGHT,
    commitments: Sequence[Occurrence] = (),
) -> bool:
    return check(blocks, [], [], TASKS, commitments, HOURS, RULES, now) == []


@st.composite
def good_days(draw: st.DrawFn) -> list[PlannedBlock]:
    """Days built to keep every rule: walk forward from 09:00 with gaps of 10 or more."""
    blocks, clock = [], 9 * 60
    for gap, length in draw(
        st.lists(st.tuples(st.integers(10, 120), st.integers(25, 90)), min_size=1)
    ):
        if clock + gap + length > 21 * 60:
            break
        blocks.append(block(clock + gap, length))
        clock += gap + length
    assume(blocks)
    return draw(st.permutations(blocks))


@st.composite
def nearly_good_days(draw: st.DrawFn) -> list[PlannedBlock]:
    """Good days with some blocks nudged, so many are accepted and many only just refused."""
    nudge = st.sampled_from([0, 0, 0, -10, -1, 1, 10])
    return [
        block(
            int((b.span.start - MIDNIGHT).total_seconds() / 60) + draw(nudge),
            b.span.minutes + draw(nudge),
        )
        for b in draw(good_days())
    ]


@given(good_days())
def test_a_plan_that_keeps_every_rule_is_accepted(day: list[PlannedBlock]) -> None:
    assert accepted(day)


@given(nearly_good_days())
def test_an_accepted_plan_keeps_every_rule(day: list[PlannedBlock]) -> None:
    assume(accepted(day))
    minutes = [(int((b.span.start - MIDNIGHT).total_seconds() / 60), b.span.minutes) for b in day]
    assert all(start >= 9 * 60 and start + length <= 21 * 60 for start, length in minutes)
    assert all(25 <= length <= 90 for _, length in minutes)
    for (a, a_length), (b, b_length) in combinations(minutes, 2):
        assert a + a_length + 10 <= b or b + b_length + 10 <= a


@given(good_days(), st.data())
def test_breaking_one_rule_gets_the_plan_refused(
    day: list[PlannedBlock], data: st.DataObject
) -> None:
    index = data.draw(st.integers(0, len(day) - 1))
    span = day[index].span
    start = int((span.start - MIDNIGHT).total_seconds() / 60)
    bad = data.draw(
        st.sampled_from(
            [
                block(8 * 60 + 59, 25),  # before planning hours
                block(20 * 60 + 36, 25),  # past the end of them
                block(start, 24),
                block(start, 91),
                block(start, 0),
                block(start, span.minutes, task=UUID(int=2)),
                PlannedBlock(TASK, Span(span.start + timedelta(seconds=1), span.end)),
            ]
        )
    )
    assert not accepted([*day[:index], bad, *day[index + 1 :]])
    assert not accepted([*day, block(start + span.minutes + 9, 25)])  # too short a break
    assert not accepted(day, now=span.start + timedelta(minutes=1))


@given(good_days(), st.data())
def test_a_plan_is_refused_exactly_when_it_changes_a_pinned_block(
    day: list[PlannedBlock], data: st.DataObject
) -> None:
    pinned = data.draw(st.lists(st.sampled_from(day), unique=True))
    left = data.draw(st.lists(st.sampled_from(day), unique=True))
    problems = check(left, [], pinned, TASKS, [], HOURS, RULES, MIDNIGHT)
    assert len(problems) == len(set(pinned) - set(left))


def test_a_pinned_block_may_break_a_rule_it_kept_when_it_was_planned() -> None:
    early = block(8 * 60, 20)  # planned under other settings
    assert check([early], [], [early], TASKS, [], HOURS, RULES, MIDNIGHT) == []
    assert not accepted([early])


@given(good_days(), st.integers(0, 24 * 60), st.integers(1, 180))
def test_a_plan_is_refused_exactly_when_it_shares_a_minute_with_a_commitment(
    day: list[PlannedBlock], start: int, length: int
) -> None:
    lecture = Occurrence(UUID(int=3), "Lecture", block(start, length).span)
    taken = set(range(start, start + length))
    planned = {
        int((b.span.start - MIDNIGHT).total_seconds() / 60) + minute
        for b in day
        for minute in range(b.span.minutes)
    }
    assert accepted(day, commitments=[lecture]) == taken.isdisjoint(planned)
