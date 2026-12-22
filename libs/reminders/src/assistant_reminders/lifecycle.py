"""Reminder lifecycle rules.

    scheduled --due time passes, scheduler fires--> fired
    scheduled | fired --complete--> completed   (terminal)
    scheduled | fired --cancel-->   cancelled   (terminal)
    scheduled | fired --snooze-->   scheduled   (new due time)

Completing a completed reminder, or cancelling a cancelled one, changes
nothing, so a client can safely retry. "Due" and "snoozed" are not stored:
due is `scheduled` with a past due time, and snoozed is `scheduled` again.
Delivery is tracked by the notifier when it exists, not here.

The model in docs/models/reminder-lifecycle/ checks these rules with two
schedulers running at once.
"""

from enum import StrEnum


class ReminderStatus(StrEnum):
    SCHEDULED = "scheduled"
    FIRED = "fired"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class HistoryAction(StrEnum):
    """What a history record says happened to a reminder."""

    CREATED = "created"
    FIRED = "fired"
    SNOOZED = "snoozed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


OPEN_STATUSES = frozenset({ReminderStatus.SCHEDULED, ReminderStatus.FIRED})


class InvalidTransitionError(Exception):
    def __init__(self, action: str, status: ReminderStatus) -> None:
        super().__init__(f"cannot {action} a reminder that is {status}")
        self.action = action
        self.status = status


def _require_open(action: str, status: ReminderStatus) -> None:
    if status not in OPEN_STATUSES:
        raise InvalidTransitionError(action, status)


def complete(status: ReminderStatus) -> ReminderStatus:
    if status is ReminderStatus.COMPLETED:
        return status
    _require_open("complete", status)
    return ReminderStatus.COMPLETED


def cancel(status: ReminderStatus) -> ReminderStatus:
    if status is ReminderStatus.CANCELLED:
        return status
    _require_open("cancel", status)
    return ReminderStatus.CANCELLED


def snooze(status: ReminderStatus) -> ReminderStatus:
    _require_open("snooze", status)
    return ReminderStatus.SCHEDULED


def fire(status: ReminderStatus) -> ReminderStatus:
    if status is not ReminderStatus.SCHEDULED:
        raise InvalidTransitionError("fire", status)
    return ReminderStatus.FIRED
