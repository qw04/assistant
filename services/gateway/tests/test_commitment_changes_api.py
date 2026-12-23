"""Editing a commitment, ending a weekly one and skipping a week, as a client does."""

from typing import Any
from uuid import uuid4

import httpx
import pytest

LECTURE = {
    "title": "Lecture",
    "starts_at": "2027-01-09T09:00:00Z",
    "ends_at": "2027-01-09T10:00:00Z",
    "repeats": "weekly",
}


async def commit(client: httpx.AsyncClient, **changes: Any) -> dict[str, Any]:
    response = await client.post("/commitments", json=LECTURE | changes)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def starts(client: httpx.AsyncClient, *days: str) -> list[str]:
    """When the commitments of these days start."""
    plans = [(await client.get(f"/day-plans/{day}")).json() for day in days]
    return [c["starts_at"] for plan in plans for c in plan["commitments"]]


def message(refused: httpx.Response) -> str:
    assert refused.status_code == 422, refused.text
    [problem] = refused.json()["detail"]
    return str(problem["msg"])


@pytest.mark.parametrize("last_day", ["2027-01-23", "2027-01-29"])
async def test_a_weekly_commitment_happens_up_to_its_last_day(
    client: httpx.AsyncClient, last_day: str
) -> None:
    made = await commit(client, last_day=last_day)
    assert made["last_day"] == last_day
    assert await starts(client, "2027-01-16", "2027-01-23", "2027-01-30", "2027-02-06") == [
        "2027-01-16T09:00:00Z",
        "2027-01-23T09:00:00Z",
    ]


async def test_adding_with_a_last_day_can_be_retried(client: httpx.AsyncClient) -> None:
    # In London it is still the 9th, but the 10th in India.
    late = {"starts_at": "2027-01-09T22:00:00Z", "ends_at": "2027-01-09T23:00:00Z"}
    body = LECTURE | late | {"id": str(uuid4()), "last_day": "2027-01-09"}
    made = await client.post("/commitments", json=body)
    await client.patch("/settings", json={"timezone": "Asia/Kolkata"})
    retry = await client.post("/commitments", json=body)
    assert (made.status_code, retry.status_code) == (201, 200)
    assert retry.json() == made.json()
    other = await client.post("/commitments", json=body | {"last_day": "2027-01-16"})
    assert other.status_code == 409


async def test_the_last_day_is_read_on_the_clock_it_was_added_in(
    client: httpx.AsyncClient,
) -> None:
    # 00:30 in London in summer is 23:30 the day before in UTC, and the clocks go back
    # between the first and the last.
    night = {"starts_at": "2027-10-22T23:30:00Z", "ends_at": "2027-10-23T00:30:00Z"}
    await commit(client, last_day="2027-11-06", **night)
    await client.patch("/settings", json={"timezone": "America/New_York"})
    days = ["2027-10-22", "2027-10-29", "2027-11-05", "2027-11-12", "2027-11-13"]
    assert await starts(client, *days) == [
        "2027-10-22T23:30:00Z",
        "2027-10-29T23:30:00Z",
        "2027-11-06T00:30:00Z",
    ]


@pytest.mark.parametrize(
    ("bad", "why"),
    [
        (
            {"last_day": "2027-01-08"},
            "last_day must not be before the first day, 2027-01-09 in Europe/London",
        ),
        (
            {"last_day": "2027-01-23", "repeats": None},
            "only a commitment that repeats can have a last_day",
        ),
        ({"ends_at": LECTURE["starts_at"]}, "ends_at must be after starts_at"),
        (
            {"ends_at": "2027-01-16T09:01:00Z"},
            "a weekly commitment must last at most a week",
        ),
    ],
)
async def test_adding_says_what_makes_no_sense(
    client: httpx.AsyncClient, bad: dict[str, Any], why: str
) -> None:
    assert message(await client.post("/commitments", json=LECTURE | bad)) == why
    assert (await client.get("/commitments")).json() == []
