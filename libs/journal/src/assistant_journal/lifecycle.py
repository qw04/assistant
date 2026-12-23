"""Lifecycle rules for what is found in an entry: actions and new categories.

An action:

    waiting --confirm--> confirming --finish--> confirmed
    waiting --dismiss--> dismissed                          (terminal)
    waiting --replace--> replaced                           (terminal)
    confirmed --undo--> undoing --finish undo--> dismissed

An action is `confirming` from when the owner's answer is saved until its task or
reminder is known to exist. Those are kept in other schemas, so they can't be saved
together with the answer (ADR 0002); after a crash in between, confirming again
finishes the job. It is `undoing` in the same way until its task or reminder is known
to be gone. A new reading of the entry replaces what still waits. Repeating an answer
changes nothing.

A new category that a reading suggests is the owner's to accept, dismiss or leave
until it is replaced. All of it is in one schema, so nothing can be cut short.

The model in docs/models/journal-action/ checks the rules for actions with two devices
answering at once and crashing at any step.
"""

from collections.abc import Callable
from enum import StrEnum
from typing import Literal


class ActionStatus(StrEnum):
    WAITING = "waiting"
    CONFIRMING = "confirming"
    CONFIRMED = "confirmed"
    UNDOING = "undoing"
    DISMISSED = "dismissed"
    REPLACED = "replaced"


class SuggestionStatus(StrEnum):
    """Of a new category that a reading suggests."""

    WAITING = "waiting"
    ACCEPTED = "accepted"
    DISMISSED = "dismissed"
    REPLACED = "replaced"


type Step = Callable[[ActionStatus], ActionStatus]

CUT_SHORT_STATUSES = frozenset({ActionStatus.CONFIRMING, ActionStatus.UNDOING})
UNFINISHED_STATUSES = CUT_SHORT_STATUSES | {ActionStatus.WAITING}


class InvalidActionStepError(Exception):
    def __init__(self, step: str, status: ActionStatus) -> None:
        super().__init__(f"cannot {step} an action that is {status}")


class InvalidSuggestionStepError(Exception):
    def __init__(self, step: str, status: SuggestionStatus) -> None:
        super().__init__(f"cannot {step} a suggested category that is {status}")


def confirm(status: ActionStatus) -> ActionStatus:
    if status in (ActionStatus.UNDOING, ActionStatus.DISMISSED, ActionStatus.REPLACED):
        raise InvalidActionStepError("confirm", status)
    return ActionStatus.CONFIRMING if status is ActionStatus.WAITING else status


def finish(status: ActionStatus) -> ActionStatus:
    if status not in (ActionStatus.CONFIRMING, ActionStatus.CONFIRMED):
        raise InvalidActionStepError("finish", status)
    return ActionStatus.CONFIRMED


def dismiss(status: ActionStatus) -> ActionStatus:
    if status not in (ActionStatus.WAITING, ActionStatus.DISMISSED):
        raise InvalidActionStepError("dismiss", status)
    return ActionStatus.DISMISSED


def undo(status: ActionStatus) -> ActionStatus:
    """One already dismissed stays so, because it may have been undone before."""
    if status not in (ActionStatus.CONFIRMED, ActionStatus.UNDOING, ActionStatus.DISMISSED):
        raise InvalidActionStepError("undo", status)
    return ActionStatus.UNDOING if status is ActionStatus.CONFIRMED else status


def finish_undo(status: ActionStatus) -> ActionStatus:
    if status not in (ActionStatus.UNDOING, ActionStatus.DISMISSED):
        raise InvalidActionStepError("finish undoing", status)
    return ActionStatus.DISMISSED


def replace(status: ActionStatus) -> ActionStatus:
    if status is not ActionStatus.WAITING:
        raise InvalidActionStepError("replace", status)
    return ActionStatus.REPLACED


type Settled = Literal[
    SuggestionStatus.ACCEPTED, SuggestionStatus.DISMISSED, SuggestionStatus.REPLACED
]
_SETTLING: dict[SuggestionStatus, str] = {
    SuggestionStatus.ACCEPTED: "accept",
    SuggestionStatus.DISMISSED: "dismiss",
    SuggestionStatus.REPLACED: "replace",
}


def settle_suggestion(status: SuggestionStatus, to: Settled) -> SuggestionStatus:
    if status not in (SuggestionStatus.WAITING, to):
        raise InvalidSuggestionStepError(_SETTLING[to], status)
    return to
