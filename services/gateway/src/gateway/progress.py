"""Working out which entries still have something to do.

Tasks, reminders and actions are kept by three libraries, so they are joined here
(ADR 0001, 0002). Nothing is saved: it always follows from what they hold.
"""

from enum import StrEnum
from typing import Annotated

from fastapi import Depends, Request

from assistant_journal.actions import ActionStore
from assistant_journal.store import PickedEntries
from assistant_planner.store import PlannerStore
from assistant_reminders.store import ReminderStore


class Progress(StrEnum):
    """How far the owner is with what an entry led to."""

    NOTHING_TO_DO = "nothing_to_do"
    OPEN = "open"
    ALL_DONE = "all_done"


class ProgressReader:
    def __init__(
        self, actions: ActionStore, planner: PlannerStore, reminders: ReminderStore
    ) -> None:
        self._actions = actions
        self._planner = planner
        self._reminders = reminders

    async def entries_with(self, user_id: str, progress: Progress) -> PickedEntries:
        """Which entries have this progress.

        The order of reading matters, because things can change in between: an action
        becomes a task or reminder, and those go from open to completed. Read in that
        order, none is missed.
        """
        unfinished = await self._actions.unfinished(user_id)
        still_open = (
            {action.entry_id for action in unfinished}
            | await self._planner.entries_with_open_tasks(user_id)
            | await self._reminders.entries_with_open_reminders(user_id)
        )
        if progress is Progress.OPEN:
            return PickedEntries(still_open)
        completed = await self._planner.entries_with_completed_tasks(
            user_id
        ) | await self._reminders.entries_with_completed_reminders(user_id)
        if progress is Progress.ALL_DONE:
            return PickedEntries(completed - still_open)
        return PickedEntries(completed | still_open, leave_out=True)


def _progress_reader(request: Request) -> ProgressReader:
    state = request.app.state
    return ProgressReader(state.actions, state.planner, state.store)


Progresses = Annotated[ProgressReader, Depends(_progress_reader)]
