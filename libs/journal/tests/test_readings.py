"""Generated readings: a valid one is saved whole, and an invalid one changes nothing."""

import asyncio
import time
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.engine import make_sessions
from assistant_journal.actions import ActionDetails, ReminderDetails, TaskDetails
from assistant_journal.categories import CategoryStore, NewCategory
from assistant_journal.models import Importance
from assistant_journal.readings import (
    EntryFindings,
    FoundAction,
    QuotedText,
    Reading,
    ReadingRefusedError,
    ReadingStore,
    SavedReading,
    check,
)
from assistant_journal.store import JournalStore, NewEntry

ME = "owner of generated entries"
NOW = datetime(2027, 1, 9, 6, 0, tzinfo=UTC)
SENTENCES = ["Practise scales.", "Ring the tuner!", "Buy tea?", "Café at 9"]
TEXT = " ".join(SENTENCES)
CATEGORIES = {UUID(int=1): "Piano", UUID(int=2): "Health"}

titles = st.sampled_from(["Practise", "Ring", "Buy"])
moments = st.integers(0, 10_000).map(lambda minutes: NOW + timedelta(minutes=minutes))
details: st.SearchStrategy[ActionDetails] = st.one_of(
    st.builds(
        TaskDetails,
        title=titles,
        duration_minutes=st.none() | st.integers(1, 6000),
        deadline=st.none() | moments,
        importance=st.none() | st.sampled_from(Importance),
        activity=st.none() | st.just("piano practice"),
    ),
    st.builds(
        ReminderDetails, title=titles, due_at=moments, notes=st.none() | st.just("the pedal")
    ),
)
good_readings = st.builds(
    Reading,
    text_version=st.just(1),
    category_ids=st.lists(st.sampled_from(list(CATEGORIES)), max_size=3),
    new_categories=st.lists(st.sampled_from(["Lessons", "Mood", "Food"]), unique=True),
    actions=st.lists(
        st.builds(
            FoundAction,
            sentence=st.sampled_from(SENTENCES),
            details=details,
            add_now=st.booleans(),
        ),
        max_size=5,
        unique_by=lambda action: (action.sentence, action.details),
    ),
)


@st.composite
def bad_readings(draw: st.DrawFn) -> tuple[Reading, int]:
    """A good reading with some faults put in, and how many."""
    good = draw(good_readings)
    faults = draw(st.sets(st.sampled_from(["category", "name", "sentence", "twice"]), min_size=1))
    category_ids, names, actions = (
        list(good.category_ids),
        list(good.new_categories),
        list(good.actions),
    )
    if "category" in faults:
        category_ids.insert(draw(st.integers(0, len(category_ids))), UUID(int=3))
    if "name" in faults:
        names.insert(draw(st.integers(0, len(names))), draw(st.sampled_from(["PIANO", "Health"])))
    if "sentence" in faults:
        elsewhere = FoundAction("Never written.", draw(details), draw(st.booleans()))
        actions.insert(draw(st.integers(0, len(actions))), elsewhere)
    if "twice" in faults:
        again = FoundAction(SENTENCES[0], TaskDetails("Twice"), draw(st.booleans()))
        actions += [again, again]
    return Reading(1, category_ids, names, actions), len(faults)


@given(good_readings)
def test_a_good_reading_has_no_problems(reading: Reading) -> None:
    assert check(reading, QuotedText(TEXT), CATEGORIES, []) == []


@given(bad_readings())
def test_every_fault_is_a_problem_of_its_own(bad: tuple[Reading, int]) -> None:
    reading, faults = bad
    assert len(check(reading, QuotedText(TEXT), CATEGORIES, [])) == faults


few_words = st.lists(st.sampled_from(["la", "La!", "di"]), max_size=12).map(" ".join)


@given(few_words, few_words, few_words)
def test_two_sentences_share_a_place_if_they_share_a_word_of_the_text(
    text: str, one: str, other: str
) -> None:
    words = text.lower().replace("!", "").split()

    def places(sentence: str) -> set[int]:
        quoted = sentence.lower().replace("!", "").split()
        starts = range(len(words) - len(quoted) + 1)
        return {
            place
            for start in starts
            if words[start : start + len(quoted)] == quoted
            for place in range(start, start + len(quoted))
        }

    quoted = QuotedText(text)
    assert (quoted.quote(one).places != 0) == bool(places(one))
    shared = quoted.quote(one).places & quoted.quote(other).places
    assert shared.bit_count() == len(places(one) & places(other))


async def test_the_longest_reading_is_checked_quickly_and_holds_nobody_up(
    engine: AsyncEngine,
) -> None:
    sessions = make_sessions(engine)
    readings = ReadingStore(sessions)
    text = "a " * 10_000
    entry, _ = await JournalStore(sessions).add(ME, NewEntry(uuid4(), text), NOW)
    found = [
        FoundAction(text[: 10_000 + 2 * n], TaskDetails(f"Task {n}"), add_now=False)
        for n in range(100)
    ]
    pauses = [0.0]

    async def others() -> None:
        while True:
            before = time.monotonic()
            await asyncio.sleep(0.001)
            pauses.append(time.monotonic() - before)

    waiting = asyncio.create_task(others())
    began = time.monotonic()
    saved = await readings.submit(ME, entry.id, Reading(1, [], [], found), NOW)
    took = time.monotonic() - began
    waiting.cancel()
    assert len(saved.findings.actions) == 100
    assert took < 1
    assert max(pauses) < 0.3


async def _entry(engine: AsyncEngine, user_id: str) -> UUID:
    entry, _ = await JournalStore(make_sessions(engine)).add(user_id, NewEntry(uuid4(), TEXT), NOW)
    return entry.id


@pytest.fixture(scope="module")
def examples() -> list[tuple[Reading, Reading]]:
    """Good and bad readings, drawn outside the event loop that the database needs."""
    drawn: list[tuple[Reading, Reading]] = []

    @given(good_readings, bad_readings())
    def collect(good: Reading, bad: tuple[Reading, int]) -> None:
        drawn.append((good, bad[0]))

    collect()
    return drawn


async def test_good_readings_are_saved_whole_and_bad_ones_change_nothing(
    engine: AsyncEngine, examples: list[tuple[Reading, Reading]]
) -> None:
    sessions = make_sessions(engine)
    readings = ReadingStore(sessions)
    for category_id, name in CATEGORIES.items():
        await CategoryStore(sessions).add(ME, NewCategory(category_id, name), NOW)

    async def try_out(good: Reading, bad: Reading) -> None:
        entry_id = await _entry(engine, ME)
        saved = (await readings.submit(ME, entry_id, good, NOW)).findings
        assert _summary(saved) == (
            set(good.category_ids),
            list(good.new_categories),
            [(a.sentence, a.details, a.add_now) for a in good.actions],
        )
        with pytest.raises(ReadingRefusedError):
            await readings.submit(ME, entry_id, bad, NOW)
        assert await readings.findings(ME, entry_id) == saved
        assert await readings.submit(ME, entry_id, good, NOW) == SavedReading(saved, [])

    for start in range(0, len(examples), 5):
        await asyncio.gather(*(try_out(*example) for example in examples[start : start + 5]))


def _summary(
    findings: EntryFindings,
) -> tuple[set[UUID], list[str], list[tuple[str, ActionDetails, bool]]]:
    return (
        {category.id for category in findings.entry.categories},
        [suggestion.name for suggestion in findings.suggestions],
        [(a.sentence, a.details, a.added_without_asking) for a in findings.actions],
    )
