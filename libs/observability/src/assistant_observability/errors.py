"""Describing an error for the logs."""

import traceback
from collections.abc import Iterator


def kinds_of_error(error: BaseException) -> dict[str, list[str]]:
    """The kinds of an error and of those that caused it, and where it was raised.

    Its message is left out: it can hold what someone wrote.
    """
    frames = traceback.extract_tb(error.__traceback__)
    return {
        "kinds": [f"{type(each).__module__}.{type(each).__qualname__}" for each in _causes(error)],
        "raised_at": [f"{frame.filename}:{frame.lineno} {frame.name}" for frame in frames],
    }


def _causes(error: BaseException | None) -> Iterator[BaseException]:
    while error is not None:
        yield error
        error = error.__cause__
