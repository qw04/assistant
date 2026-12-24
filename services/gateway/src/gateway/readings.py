from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from assistant_journal.readings import ReadingRefusedError, ReadingStore, StaleReadingError
from gateway.actions import Actions, action_errors, finish_confirming
from gateway.auth import Owner
from gateway.categories import Categories
from gateway.journal import AddOns, entry_errors, shown
from gateway.owner_settings import JournalSettings, OwnerSettings
from gateway.planner import Planner
from gateway.refusals import refused
from gateway.reminders import Store as Reminders
from gateway.schemas import (
    CategoryOut,
    EntryFindingsOut,
    ReadingIn,
    ReadingInputsOut,
    SavedReadingOut,
)
from gateway.slots import ask

router = APIRouter(prefix="/entries/{entry_id}", tags=["journal"])


def _readings(request: Request) -> ReadingStore:
    store: ReadingStore = request.app.state.readings
    return store


Readings = Annotated[ReadingStore, Depends(_readings)]

# The slot for whatever reads entries later. It gets an entry's inputs and returns a
# reading as data in the shape of ReadingIn, which is checked here rather than trusted.
type EntryReader = Callable[[ReadingInputsOut], Awaitable[object]]

_DELETED: dict[int | str, dict[str, Any]] = {409: {"description": "The entry is deleted"}}
_REFUSALS: dict[int | str, dict[str, Any]] = {
    409: {"description": "The text was edited since it was read, or the entry is deleted"},
    422: {
        "description": "The reading breaks a rule. Up to 20 problems are listed; nothing is saved"
    },
}


@router.get("/reading/inputs", responses=_DELETED)
async def get_reading_inputs(
    entry_id: UUID,
    owner: Owner,
    readings: Readings,
    categories: Categories,
    planner: Planner,
    add_ons: AddOns,
    settings: OwnerSettings,
    journal_settings: JournalSettings,
) -> ReadingInputsOut:
    """Everything needed to read an entry.

    That is the entry, your categories, what was found in it before and how you
    answered, the activities your tasks have, your time zone and whether to always ask.
    """
    with entry_errors():
        findings = await readings.findings(owner, entry_id)
    [entry] = await shown(owner, add_ons, findings.entry)
    return ReadingInputsOut(
        **dict(EntryFindingsOut.of(findings, entry)),
        categories=[CategoryOut.of(category) for category in await categories.list(owner)],
        activities=sorted({t.activity for t in await planner.list_tasks(owner) if t.activity}),
        timezone=(await settings.get(owner)).timezone,
        always_ask=(await journal_settings.get(owner)).always_ask,
    )


@router.put("/reading", responses=_REFUSALS)
async def submit_reading(
    entry_id: UUID,
    body: ReadingIn,
    owner: Owner,
    readings: Readings,
    actions: Actions,
    planner: Planner,
    reminders: Reminders,
    add_ons: AddOns,
    request: Request,
) -> SavedReadingOut:
    """Save a whole reading of an entry: its categories, new ones to suggest, and its actions.

    It replaces the suggestions you haven't answered. Your answers, the actions you added
    by hand and the categories you set stay. A sentence with one of those actions, or
    one added without asking, gets no new ones, however they are worded: `left_out` lists them.
    An action with `add_now` gets its task or reminder at once, unless you set that every
    action asks first; `/actions/{id}/undo` takes it back. Sending the same reading again
    changes nothing, and finishes one that was cut short.
    """
    clock: Callable[[], datetime] = request.app.state.planner_clock
    try:
        with entry_errors():
            saved = await readings.submit(owner, entry_id, body.to_reading(), clock())
    except StaleReadingError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except ReadingRefusedError as exc:
        raise refused(
            [{"type": "reading", "loc": ["body", *p.place], "msg": p.message} for p in exc.problems]
        ) from None
    with action_errors():
        finished = [
            await finish_confirming(owner, action, actions, planner, reminders, add_ons)
            for action in saved.findings.actions
        ]
    [entry] = await shown(owner, add_ons, saved.findings.entry)
    findings = EntryFindingsOut.of(replace(saved.findings, actions=finished), entry)
    return SavedReadingOut(**dict(findings), left_out=list(saved.left_out))


@router.post(
    "/read",
    responses=_REFUSALS
    | {
        502: {"description": "The reading code failed; nothing changed"},
        503: {"description": "Nothing is plugged in to read entries"},
    },
)
async def read_entry(
    entry_id: UUID,
    owner: Owner,
    readings: Readings,
    categories: Categories,
    actions: Actions,
    planner: Planner,
    reminders: Reminders,
    add_ons: AddOns,
    settings: OwnerSettings,
    journal_settings: JournalSettings,
    request: Request,
) -> SavedReadingOut:
    """Have the plugged-in entry reader read an entry, and submit what it returns.

    Nothing is plugged in yet (ADR 0012), so this answers 503. A returned reading
    gets the same checks as any other.
    """
    make_reading: EntryReader | None = request.app.state.entry_reader
    if make_reading is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "nothing is set up to read entries yet"
        )
    inputs = await get_reading_inputs(
        entry_id, owner, readings, categories, planner, add_ons, settings, journal_settings
    )
    submitted = await ask(make_reading, inputs, ReadingIn, "reading", entry_id=str(entry_id))
    return await submit_reading(
        entry_id, submitted, owner, readings, actions, planner, reminders, add_ons, request
    )
