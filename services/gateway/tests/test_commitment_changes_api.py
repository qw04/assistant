"""Editing a commitment, ending a weekly one and skipping a week, as a client does."""

from datetime import UTC, datetime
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


async def edit(client: httpx.AsyncClient, made: dict[str, Any], **changes: Any) -> dict[str, Any]:
    response = await client.patch(f"/commitments/{made['id']}", json=changes)
    assert response.status_code == 200, response.text
    edited: dict[str, Any] = response.json()
    return edited


async def test_an_edit_changes_every_week_past_ones_included(
    client: httpx.AsyncClient, clock: Any
) -> None:
    made = await commit(client)
    clock.now = datetime(2027, 1, 20, 12, 0, tzinfo=UTC)
    later = {"starts_at": "2027-01-09T14:00:00Z", "ends_at": "2027-01-09T16:00:00Z"}
    edited = await edit(client, made, title="Seminar", **later)
    assert edited == made | later | {"title": "Seminar", "change_number": edited["change_number"]}
    assert edited["change_number"] > made["change_number"]
    assert (await client.get(f"/commitments/{made['id']}")).json() == edited
    for day in ("2027-01-09", "2027-01-23"):
        plan = (await client.get(f"/day-plans/{day}")).json()
        assert [(c["title"], c["starts_at"], c["ends_at"]) for c in plan["commitments"]] == [
            ("Seminar", f"{day}T14:00:00Z", f"{day}T16:00:00Z")
        ]


async def test_an_edit_can_be_retried_and_so_can_the_create_before_it(
    client: httpx.AsyncClient,
) -> None:
    body = LECTURE | {"id": str(uuid4())}
    made = (await client.post("/commitments", json=body)).json()
    edited = await edit(client, made, title="Seminar", last_day="2027-01-23")
    assert await edit(client, made, title="Seminar", last_day="2027-01-23") == edited
    retried = await client.post("/commitments", json=body)
    assert (retried.status_code, retried.json()) == (200, edited)


async def test_the_last_day_can_be_set_changed_and_removed_later(
    client: httpx.AsyncClient,
) -> None:
    made = await commit(client)
    days = ("2027-01-16", "2027-01-23", "2027-01-30")
    for last_day, weeks in (("2027-01-16", 1), ("2027-01-23", 2), (None, 3)):
        assert (await edit(client, made, last_day=last_day))["last_day"] == last_day
        assert len(await starts(client, *days)) == weeks


async def test_the_weekly_repeat_can_be_removed_and_added(client: httpx.AsyncClient) -> None:
    made = await commit(client, last_day="2027-01-23")
    once = await edit(client, made, repeats=None)
    assert (once["repeats"], once["last_day"]) == (None, None)
    assert await starts(client, "2027-01-09", "2027-01-16") == ["2027-01-09T09:00:00Z"]

    # It becomes weekly while the owner is in India, so it keeps to that clock from now on.
    await client.patch("/settings", json={"timezone": "Asia/Kolkata"})
    weekly = await edit(client, made, repeats="weekly")
    assert (weekly["timezone"], weekly["last_day"]) == ("Asia/Kolkata", None)
    assert await starts(client, "2027-01-30", "2027-04-03") == [
        "2027-01-30T09:00:00Z",
        "2027-04-03T09:00:00Z",
    ]


async def test_an_edit_keeps_to_the_clock_it_was_added_in(client: httpx.AsyncClient) -> None:
    made = await commit(client)
    await client.patch("/settings", json={"timezone": "Asia/Kolkata"})
    edited = await edit(client, made, title="Seminar", last_day="2027-04-03")
    assert edited["timezone"] == "Europe/London"
    # 09:00 in London, which is an hour earlier in UTC in summer.
    assert await starts(client, "2027-03-27", "2027-04-03", "2027-04-10") == [
        "2027-03-27T09:00:00Z",
        "2027-04-03T08:00:00Z",
    ]


async def test_an_edit_onto_a_block_marks_the_day_and_one_off_it_clears_that(
    client: httpx.AsyncClient,
) -> None:
    made = await commit(client)
    task = {"title": "Practise scales", "duration_minutes": 60}
    block = {
        "task_id": (await client.post("/tasks", json=task)).json()["id"],
        "starts_at": "2027-01-16T11:00:00Z",
        "ends_at": "2027-01-16T12:00:00Z",
    }
    body = {"day": "2027-01-16", "base_version": 0, "blocks": [block]}
    planned = (await client.put("/day-plans/2027-01-16", json=body)).json()
    assert planned["out_of_date"] is False

    await edit(client, made, ends_at="2027-01-09T11:30:00Z")
    clashing = (await client.get("/day-plans/2027-01-16")).json()
    assert clashing["out_of_date_reasons"] == [
        {
            "reason": "commitment_clash",
            "message": '"Practise scales" overlaps "Lecture"',
            "block_id": planned["blocks"][0]["id"],
            "commitment_id": made["id"],
        }
    ]
    assert (clashing["version"], clashing["blocks"]) == (1, planned["blocks"])

    await edit(client, made, ends_at="2027-01-09T11:00:00Z")
    cleared = (await client.get("/day-plans/2027-01-16")).json()
    assert (cleared["out_of_date"], cleared["blocks"]) == (False, planned["blocks"])


@pytest.mark.parametrize(
    ("bad", "why"),
    [
        ({"ends_at": "2027-01-09T08:00:00Z"}, "ends_at must be after starts_at"),
        ({"starts_at": "2027-01-09T10:00:00Z"}, "ends_at must be after starts_at"),
        (
            {"ends_at": "2027-01-16T09:01:00Z"},
            "a weekly commitment must last at most a week",
        ),
        (
            {"last_day": "2027-01-08"},
            "last_day must not be before the first day, 2027-01-09 in Europe/London",
        ),
        (
            {"starts_at": "2027-02-06T09:00:00Z", "ends_at": "2027-02-06T10:00:00Z"},
            "last_day must not be before the first day, 2027-02-06 in Europe/London",
        ),
        (
            {"repeats": None, "last_day": "2027-01-23"},
            "only a commitment that repeats can have a last_day",
        ),
        ({}, "Value error, send at least one field to change"),
        ({"title": None}, "Value error, title can't be null"),
        ({"starts_at": None}, "Value error, starts_at can't be null"),
        ({"title": ""}, "Value should have at least 1 item after validation, not 0"),
        ({"timezone": "Asia/Kolkata"}, "Extra inputs are not permitted"),
    ],
)
async def test_an_edit_that_makes_no_sense_is_refused(
    client: httpx.AsyncClient, bad: dict[str, Any], why: str
) -> None:
    made = await commit(client, last_day="2027-01-30")
    assert message(await client.patch(f"/commitments/{made['id']}", json=bad)) == why
    assert (await client.get("/commitments")).json() == [made]


async def test_a_deleted_commitment_cant_be_edited(client: httpx.AsyncClient) -> None:
    made = await commit(client)
    path = f"/commitments/{made['id']}"
    deleted = (await client.delete(path)).json()
    refused = await client.patch(path, json={"title": "Seminar"})
    assert (refused.status_code, refused.json()["detail"]) == (409, "the commitment was deleted")
    assert (await client.get(path)).json() == deleted


async def test_an_imported_event_can_only_be_changed_in_its_own_calendar(
    client: httpx.AsyncClient,
) -> None:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//test//EN",
        "BEGIN:VEVENT",
        "UID:dentist",
        "DTSTAMP:20270101T000000Z",
        "DTSTART:20270109T090000Z",
        "DTEND:20270109T100000Z",
        "SUMMARY:Dentist",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    imported = await client.post(
        "/calendars/file",
        params={"name": "Mine"},
        content="\r\n".join(lines),
        headers={"Content-Type": "text/calendar"},
    )
    assert imported.status_code == 201, imported.text
    [event] = (await client.get("/day-plans/2027-01-09")).json()["commitments"]
    refused = await client.patch(f"/commitments/{event['commitment_id']}", json={"title": "x"})
    assert refused.status_code == 409
    assert refused.json()["detail"] == "it is imported, so change it in its own calendar"


async def test_an_unknown_commitment_cant_be_edited(client: httpx.AsyncClient) -> None:
    refused = await client.patch(f"/commitments/{uuid4()}", json={"title": "Seminar"})
    assert refused.status_code == 404
