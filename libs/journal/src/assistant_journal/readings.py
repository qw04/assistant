"""Checking and saving a reading of an entry: its categories and the actions in it.

What makes a reading is left open (ADR 0012), so nothing here trusts it.
"""

import unicodedata
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid7

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_journal import lifecycle
from assistant_journal.actions import Action, ActionDetails, detail_columns, details_of
from assistant_journal.categories import current_categories
from assistant_journal.lifecycle import ActionStatus, SuggestionStatus
from assistant_journal.models import (
    ActionRow,
    CategorySuggestionRow,
    ChangeCounterRow,
    EntryRow,
)
from assistant_journal.settings import current_settings
from assistant_journal.store import Entry, editable_row, entry_of, set_categories
from assistant_journal.suggestions import CategorySuggestion


@dataclass(frozen=True)
class FoundAction:
    """`add_now` asks for its task or reminder to be made without waiting for the owner."""

    sentence: str
    details: ActionDetails
    add_now: bool


@dataclass(frozen=True)
class Reading:
    """Everything found in one version of an entry's text."""

    text_version: int
    category_ids: Sequence[UUID]
    new_categories: Sequence[str]
    actions: Sequence[FoundAction]


@dataclass(frozen=True)
class Problem:
    """What is wrong with the part of a reading at this place."""

    place: tuple[Literal["category_ids", "new_categories", "actions"], int, *tuple[str, ...]]
    message: str


@dataclass(frozen=True)
class EntryFindings:
    """An entry with what readings found in it and the owner's answers, replaced ones aside."""

    entry: Entry
    actions: Sequence[Action]
    suggestions: Sequence[CategorySuggestion]


@dataclass(frozen=True)
class SavedReading:
    """`left_out` are the indexes of its actions in sentences that were settled before."""

    findings: EntryFindings
    left_out: Sequence[int]


class StaleReadingError(Exception):
    def __init__(self, read: int, current: int) -> None:
        super().__init__(
            f"the reading is of version {read} of the text, which is now at version {current}"
        )


class ReadingRefusedError(Exception):
    """The reading breaks a rule. Nothing was saved."""

    def __init__(self, problems: Sequence[Problem]) -> None:
        super().__init__(f"{len(problems)} problems with the reading")
        self.problems = problems


def _words(text: str) -> tuple[str, ...]:
    """The words of a text, without the capitals, spacing and punctuation."""
    spaced = "".join(" " if unicodedata.category(c).startswith("P") else c for c in text)
    return tuple(spaced.casefold().split())


def places(sentence: str, text: str) -> frozenset[int]:
    """Which words of `text` the sentence covers, wherever it is in there.

    Two quotes that share a word are about the same sentence, although one may be longer.
    """
    quoted, words = _words(sentence), _words(text)
    return frozenset(
        place
        for start in range(len(words) - len(quoted) + 1)
        if words[start : start + len(quoted)] == quoted
        for place in range(start, start + len(quoted))
    )


def check(
    reading: Reading, text: str, categories: Mapping[UUID, str], suggested: Collection[str]
) -> list[Problem]:
    """Everything wrong with a reading of `text`.

    `categories` are the names on the owner's list, and `suggested` the new ones suggested
    for this entry before, which a repeat may have although they are on the list by now.
    """
    problems = [
        Problem(("category_ids", index), "is not one of your categories")
        for index, category_id in enumerate(reading.category_ids)
        if category_id not in categories
    ]
    listed = {name.casefold(): name for name in categories.values()}
    known = {name.casefold() for name in suggested}
    names = set[str]()
    for index, name in enumerate(reading.new_categories):
        key = name.casefold()
        if key in names:
            problems.append(Problem(("new_categories", index), "is there twice"))
        elif key in listed and key not in known:
            message = f"you already have a category called {listed[key]}"
            problems.append(
                Problem(("new_categories", index), f"{message}, so send its id in category_ids")
            )
        names.add(key)
    found = set[tuple[tuple[str, ...], ActionDetails]]()
    for index, action in enumerate(reading.actions):
        if action.sentence not in text or not places(action.sentence, text):  # half a word
            problems.append(Problem(("actions", index, "sentence"), "is not in the entry's text"))
        identity = (_words(action.sentence), action.details)
        if identity in found:
            problems.append(Problem(("actions", index), "is there twice"))
        found.add(identity)
    return problems


class ReadingStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def findings(self, user_id: str, entry_id: UUID) -> EntryFindings:
        """What a new reading of an entry should know about it. A deleted one is refused."""
        async with self._sessions() as session:
            return await _findings(session, await editable_row(session, user_id, entry_id))

    async def submit(
        self, user_id: str, entry_id: UUID, reading: Reading, now: datetime
    ) -> SavedReading:
        """Save a whole reading if it passes every check, or else none of it.

        Make the task or reminder of each action that comes back as `confirming`, and
        then call `ActionStore.finish`. After a crash, submitting it again does the rest.
        """
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            entry = await editable_row(session, user_id, entry_id)
            if reading.text_version != entry.text_version:
                raise StaleReadingError(reading.text_version, entry.text_version)
            categories = {c.id: c.name for c in await current_categories(session, user_id)}
            suggestions = await _suggestions(session, entry_id)
            suggested = [suggestion.name for suggestion in suggestions]
            if problems := check(reading, entry.text, categories, suggested):
                raise ReadingRefusedError(problems)
            if not entry.filed_by_owner:
                await set_categories(session, entry, set(reading.category_ids), change)
            _suggest(session, entry, suggestions, reading.new_categories, now, change)
            always_ask = (await current_settings(session, user_id)).always_ask
            actions = await _actions(session, entry_id)
            left_out = _keep(session, entry, actions, reading.actions, always_ask, now, change)
            await session.flush()
            return SavedReading(await _findings(session, entry), left_out)


def _suggest(
    session: AsyncSession,
    entry: EntryRow,
    before: Sequence[CategorySuggestionRow],
    names: Sequence[str],
    now: datetime,
    change: int,
) -> None:
    """Make `names` the new categories that wait, except those answered before."""
    wanted = {name.casefold(): name for name in names}
    for row in before:
        still_wanted = wanted.pop(row.name.casefold(), None) is not None
        if row.status is SuggestionStatus.WAITING and not still_wanted:
            row.status = lifecycle.settle_suggestion(row.status, SuggestionStatus.REPLACED)
            row.change_number = change
    session.add_all(
        CategorySuggestionRow(
            id=uuid7(),  # in the order they were found
            user_id=entry.user_id,
            entry_id=entry.id,
            name=name,
            status=SuggestionStatus.WAITING,
            created_at=now,
            change_number=change,
        )
        for name in wanted.values()
    )


def _keep(
    session: AsyncSession,
    entry: EntryRow,
    before: Sequence[ActionRow],
    found: Sequence[FoundAction],
    always_ask: bool,
    now: datetime,
    change: int,
) -> list[int]:
    """Make `found` the actions that wait or are added, and replace the others that wait.

    A sentence is settled once an action of it was answered, added without asking, or
    added by hand. Then nothing new is added for it, because the same action may be
    worded differently this time, and its other actions go on waiting.
    Returns the indexes of those left out for that reason.
    """
    replaceable = [r for r in before if r.from_reading and r.status is ActionStatus.WAITING]
    settled = _covered((r.sentence for r in before if r not in replaceable), entry.text)
    mentioned = _covered((action.sentence for action in found), entry.text)
    waiting = {(_words(row.sentence), details_of(row)): row for row in replaceable}
    known = {(_words(row.sentence), details_of(row)) for row in before}
    left_out = []
    for index, action in enumerate(found):
        identity = (_words(action.sentence), action.details)
        if places(action.sentence, entry.text) & settled:
            if identity not in known:
                left_out.append(index)
            continue
        row = waiting.pop(identity, None)
        if row is None:
            row = ActionRow(
                id=uuid7(),  # in the order they were found
                user_id=entry.user_id,
                entry_id=entry.id,
                sentence=action.sentence,
                status=ActionStatus.WAITING,
                created_at=now,
                from_reading=True,
                added_without_asking=False,
                change_number=change,
                **detail_columns(action.details),
            )
            session.add(row)
        if action.add_now and not always_ask:
            row.status = lifecycle.confirm(row.status)
            row.added_without_asking = True
            row.change_number = change
    for row in waiting.values():
        covered = places(row.sentence, entry.text)
        if not (covered & settled and covered & mentioned):
            row.status = lifecycle.replace(row.status)
            row.change_number = change
    return left_out


def _covered(sentences: Iterable[str], text: str) -> frozenset[int]:
    return frozenset[int]().union(*(places(sentence, text) for sentence in sentences))


async def _findings(session: AsyncSession, entry: EntryRow) -> EntryFindings:
    return EntryFindings(
        entry=await entry_of(session, entry),
        actions=[Action.from_row(row) for row in await _actions(session, entry.id)],
        suggestions=[
            CategorySuggestion.from_row(row) for row in await _suggestions(session, entry.id)
        ],
    )


async def _actions(session: AsyncSession, entry_id: UUID) -> Sequence[ActionRow]:
    rows = await session.scalars(
        select(ActionRow)
        .where(ActionRow.entry_id == entry_id, ActionRow.status != ActionStatus.REPLACED)
        .order_by(ActionRow.created_at, ActionRow.id)
    )
    return rows.all()


async def _suggestions(session: AsyncSession, entry_id: UUID) -> Sequence[CategorySuggestionRow]:
    rows = await session.scalars(
        select(CategorySuggestionRow)
        .where(
            CategorySuggestionRow.entry_id == entry_id,
            CategorySuggestionRow.status != SuggestionStatus.REPLACED,
        )
        .order_by(CategorySuggestionRow.created_at, CategorySuggestionRow.id)
    )
    return rows.all()
