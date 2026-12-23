"""Lifecycle rules, as checked in docs/models/journal-action/Action.tla."""

from collections.abc import Callable
from typing import Literal

import pytest

from assistant_journal.lifecycle import (
    ActionStatus,
    InvalidActionStepError,
    InvalidSuggestionStepError,
    SuggestionStatus,
    answer_suggestion,
    confirm,
    dismiss,
    finish,
    finish_undo,
    replace,
    undo,
)

Step = Callable[[ActionStatus], ActionStatus]


W, C, D = ActionStatus.WAITING, ActionStatus.CONFIRMED, ActionStatus.DISMISSED
CONFIRMING, UNDOING = ActionStatus.CONFIRMING, ActionStatus.UNDOING
ALLOWED: dict[Step, dict[ActionStatus, ActionStatus]] = {
    # Where a step leads to the status it started from, it is a repeat and changes nothing.
    confirm: {W: CONFIRMING, CONFIRMING: CONFIRMING, C: C},
    finish: {CONFIRMING: C, C: C},
    dismiss: {W: D, D: D},
    undo: {C: UNDOING, UNDOING: UNDOING, D: D},
    finish_undo: {UNDOING: D, D: D},
    replace: {W: ActionStatus.REPLACED},
}


@pytest.mark.parametrize("step", ALLOWED)
@pytest.mark.parametrize("status", ActionStatus)
def test_an_action_takes_only_the_allowed_steps(step: Step, status: ActionStatus) -> None:
    if status in ALLOWED[step]:
        assert step(status) is ALLOWED[step][status]
    else:
        with pytest.raises(InvalidActionStepError):
            step(status)


@pytest.mark.parametrize("answer", [SuggestionStatus.ACCEPTED, SuggestionStatus.DISMISSED])
@pytest.mark.parametrize("status", SuggestionStatus)
def test_a_suggested_category_is_answered_once(
    answer: Literal[SuggestionStatus.ACCEPTED, SuggestionStatus.DISMISSED],
    status: SuggestionStatus,
) -> None:
    if status in (SuggestionStatus.WAITING, answer):
        assert answer_suggestion(status, answer) is answer
    else:
        with pytest.raises(InvalidSuggestionStepError):
            answer_suggestion(status, answer)
