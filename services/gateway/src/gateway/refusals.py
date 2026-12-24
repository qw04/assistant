"""Answers of 422: what is wrong with a request, without repeating what was sent."""

from collections.abc import Mapping, Sequence
from typing import Any, Final

from fastapi import HTTPException, status

MAX_PROBLEMS: Final = 20

# Pydantic's own words for these hold part of what was sent.
_IN_OUR_WORDS = {
    "uuid_parsing": "must be a valid UUID",
    "union_tag_invalid": "must be one of the kinds there are",
}
_LIMITS = ("min_length", "max_length")


def refused(problems: Sequence[Mapping[str, Any]]) -> HTTPException:
    """The problems at once, in the form of a request body that doesn't fit its schema."""
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _first_of(problems))


def without_values(errors: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Pydantic's errors with only what says where and what the problem is."""
    # A name that the caller made up is a value too, so the place ends before it.
    made_up_places = {tuple(e["loc"][:-1]) for e in errors if e["loc"] and e["loc"][-1] == "[key]"}
    made_up_places |= {tuple(e["loc"]) for e in errors if e["type"] == "extra_forbidden"}
    return [_without_value(error, made_up_places) for error in errors]


def _without_value(
    error: Mapping[str, Any], made_up_places: set[tuple[Any, ...]]
) -> dict[str, Any]:
    place = tuple(error["loc"])
    known = next((n for n in range(len(place)) if place[: n + 1] in made_up_places), len(place))
    if error["type"] == "recursion_depth_exceeded":  # only in fields that may hold anything
        known = 1
    problem = {
        "type": error["type"],
        "loc": list(place[:known]),
        "msg": _IN_OUR_WORDS.get(error["type"], error["msg"]),
    }
    if limits := {name: n for name, n in error.get("ctx", {}).items() if name in _LIMITS}:
        problem["ctx"] = limits
    return problem


def _first_of(problems: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    listed = [dict(problem) for problem in problems[:MAX_PROBLEMS]]
    if more := len(problems) - len(listed):
        listed.append({"type": "more", "loc": ["body"], "msg": f"and {more} more problems"})
    return listed
