"""Lifecycle rules, as checked in docs/models/reminder-lifecycle/Reminder.tla."""

from collections.abc import Callable

import pytest

from assistant_reminders.lifecycle import (
    InvalidTransitionError,
    ReminderStatus,
    cancel,
    complete,
    fire,
    snooze,
)

OPEN = [ReminderStatus.SCHEDULED, ReminderStatus.FIRED]
DONE = [ReminderStatus.COMPLETED, ReminderStatus.CANCELLED]


@pytest.mark.parametrize("status", OPEN)
def test_open_reminders_can_be_completed_cancelled_or_snoozed(status: ReminderStatus) -> None:
    assert complete(status) is ReminderStatus.COMPLETED
    assert cancel(status) is ReminderStatus.CANCELLED
    assert snooze(status) is ReminderStatus.SCHEDULED


@pytest.mark.parametrize(
    ("status", "action"),
    [
        (ReminderStatus.COMPLETED, cancel),
        (ReminderStatus.COMPLETED, snooze),
        (ReminderStatus.COMPLETED, fire),
        (ReminderStatus.CANCELLED, complete),
        (ReminderStatus.CANCELLED, snooze),
        (ReminderStatus.CANCELLED, fire),
    ],
)
def test_done_reminders_stay_done(
    status: ReminderStatus, action: Callable[[ReminderStatus], ReminderStatus]
) -> None:
    with pytest.raises(InvalidTransitionError):
        action(status)


@pytest.mark.parametrize("status", DONE)
def test_repeating_the_finishing_action_is_a_no_op(status: ReminderStatus) -> None:
    repeat = complete if status is ReminderStatus.COMPLETED else cancel
    assert repeat(status) is status


def test_only_a_scheduled_reminder_can_fire() -> None:
    assert fire(ReminderStatus.SCHEDULED) is ReminderStatus.FIRED
    with pytest.raises(InvalidTransitionError):
        fire(ReminderStatus.FIRED)
