"""Task lifecycle rules.

    open --complete--> completed   (terminal)
    open --cancel-->   cancelled   (terminal)
    open --lapse-->    lapsed --complete--> completed

A task lapses by itself, and only if a repeating task added it: it still needed time
when the next one's day came. It can still be completed, because the owner may have done it without
a plan.

Only an open task can be edited. Completing a completed task, or cancelling a
cancelled one, changes nothing, so a client can safely retry. Any task can be
deleted. That is a mark on the task, not a status, and nothing else can be done
to it afterwards.
"""

from enum import StrEnum
from typing import Literal


class TaskStatus(StrEnum):
    OPEN = "open"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    LAPSED = "lapsed"


class Importance(StrEnum):
    """How much a task matters to the owner. It decides nothing by itself."""

    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


type TaskState = TaskStatus | Literal["deleted"]


class InvalidTaskStepError(Exception):
    def __init__(self, step: str, state: TaskState) -> None:
        super().__init__(f"cannot {step} a task that is {state}")


def state_of(status: TaskStatus, deleted: bool) -> TaskState:
    """What a task counts as: once deleted, its status no longer matters."""
    return "deleted" if deleted else status


def edit(state: TaskState) -> TaskStatus:
    return _from_open("edit", state, TaskStatus.OPEN)


def complete(state: TaskState) -> TaskStatus:
    if state is TaskStatus.LAPSED:
        return TaskStatus.COMPLETED
    return _from_open("complete", state, TaskStatus.COMPLETED)


def cancel(state: TaskState) -> TaskStatus:
    return _from_open("cancel", state, TaskStatus.CANCELLED)


def lapse(state: TaskState) -> TaskStatus:
    return _from_open("lapse", state, TaskStatus.LAPSED)


def _from_open(step: str, state: TaskState, to: TaskStatus) -> TaskStatus:
    if state not in (TaskStatus.OPEN, to):
        raise InvalidTaskStepError(step, state)
    return to
