"""Task lifecycle rules.

    open --complete--> completed   (terminal)
    open --cancel-->   cancelled   (terminal)

Only an open task can be edited. Completing a completed task, or cancelling a
cancelled one, changes nothing, so a client can safely retry. Any task can be
deleted. That is a mark on the task, not a status, and nothing else can be done
to it afterwards.
"""

from enum import StrEnum


class TaskStatus(StrEnum):
    OPEN = "open"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class InvalidTaskStepError(Exception):
    def __init__(self, step: str, state: str) -> None:
        super().__init__(f"cannot {step} a task that is {state}")


def edit(status: TaskStatus, deleted: bool) -> TaskStatus:
    return _from_open("edit", status, deleted, TaskStatus.OPEN)


def complete(status: TaskStatus, deleted: bool) -> TaskStatus:
    return _from_open("complete", status, deleted, TaskStatus.COMPLETED)


def cancel(status: TaskStatus, deleted: bool) -> TaskStatus:
    return _from_open("cancel", status, deleted, TaskStatus.CANCELLED)


def _from_open(step: str, status: TaskStatus, deleted: bool, to: TaskStatus) -> TaskStatus:
    if deleted:
        raise InvalidTaskStepError(step, "deleted")
    if status not in (TaskStatus.OPEN, to):
        raise InvalidTaskStepError(step, status)
    return to
