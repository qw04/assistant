"""Lifecycle rules, as checked in docs/models/journal-action/Action.tla."""

from collections.abc import Callable

import pytest

from assistant_journal.lifecycle import (
    ActionStatus,
    InvalidActionStepError,
    confirm,
    dismiss,
    finish,
)

Step = Callable[[ActionStatus], ActionStatus]


@pytest.mark.parametrize(
    ("status", "step", "after"),
    [
        (ActionStatus.WAITING, confirm, ActionStatus.CONFIRMING),
        (ActionStatus.WAITING, dismiss, ActionStatus.DISMISSED),
        (ActionStatus.CONFIRMING, finish, ActionStatus.CONFIRMED),
        # Repeats change nothing.
        (ActionStatus.CONFIRMING, confirm, ActionStatus.CONFIRMING),
        (ActionStatus.CONFIRMED, confirm, ActionStatus.CONFIRMED),
        (ActionStatus.CONFIRMED, finish, ActionStatus.CONFIRMED),
        (ActionStatus.DISMISSED, dismiss, ActionStatus.DISMISSED),
    ],
)
def test_allowed_steps(status: ActionStatus, step: Step, after: ActionStatus) -> None:
    assert step(status) is after


@pytest.mark.parametrize(
    ("status", "step"),
    [
        (ActionStatus.DISMISSED, confirm),
        (ActionStatus.CONFIRMING, dismiss),
        (ActionStatus.CONFIRMED, dismiss),
        (ActionStatus.WAITING, finish),
        (ActionStatus.DISMISSED, finish),
    ],
)
def test_every_other_step_is_refused(status: ActionStatus, step: Step) -> None:
    with pytest.raises(InvalidActionStepError):
        step(status)
