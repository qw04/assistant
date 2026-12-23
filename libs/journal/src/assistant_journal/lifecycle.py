"""Lifecycle rules for an action found in an entry.

    waiting --confirm--> confirming --finish--> confirmed   (terminal)
    waiting --dismiss--> dismissed                          (terminal)

An action is `confirming` from when the owner's answer is saved until its task or
reminder is known to exist. Those are kept in other schemas, so they can't be saved
together with the answer (ADR 0002); after a crash in between, confirming again
finishes the job. Repeating an answer changes nothing.

The model in docs/models/journal-action/ checks these rules with two devices
answering at once and crashing at any step.
"""

from collections.abc import Callable
from enum import StrEnum


class ActionStatus(StrEnum):
    WAITING = "waiting"
    CONFIRMING = "confirming"
    CONFIRMED = "confirmed"
    DISMISSED = "dismissed"


type Step = Callable[[ActionStatus], ActionStatus]

UNFINISHED_STATUSES = frozenset({ActionStatus.WAITING, ActionStatus.CONFIRMING})


class InvalidActionStepError(Exception):
    def __init__(self, step: str, status: ActionStatus) -> None:
        super().__init__(f"cannot {step} an action that is {status}")


def confirm(status: ActionStatus) -> ActionStatus:
    if status is ActionStatus.DISMISSED:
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
