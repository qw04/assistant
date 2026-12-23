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


async def plan(client: httpx.AsyncClient, day: str, start: str, end: str) -> httpx.Response:
    """Submit a first plan for the day, with one block."""
    task = {"title": "Practise scales", "duration_minutes": 60}
    block = {
        "task_id": (await client.post("/tasks", json=task)).json()["id"],
        "starts_at": f"{day}T{start}:00Z",
        "ends_at": f"{day}T{end}:00Z",
    }
    body = {"day": day, "base_version": 0, "blocks": [block]}
    return await client.put(f"/day-plans/{day}", json=body)


async def test_an_edit_onto_a_block_marks_the_day_and_one_off_it_clears_that(
    client: httpx.AsyncClient,
) -> None:
    made = await commit(client)
    planned = (await plan(client, "2027-01-16", "11:00", "12:00")).json()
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


async def test_a_deleted_commitment_cant_be_changed(client: httpx.AsyncClient) -> None:
    made = await commit(client)
    path = f"/commitments/{made['id']}"
    deleted = (await client.delete(path)).json()
    for refused in (
        await client.patch(path, json={"title": "Seminar"}),
        await client.put(f"{path}/skipped-days/2027-01-16"),
        await client.delete(f"{path}/skipped-days/2027-01-16"),
    ):
        assert refused.status_code == 409
        assert refused.json()["detail"] == "the commitment was deleted"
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
    path = f"/commitments/{event['commitment_id']}"
    for refused in (
        await client.patch(path, json={"title": "x"}),
        await client.put(f"{path}/skipped-days/2027-01-09"),
        await client.delete(f"{path}/skipped-days/2027-01-09"),
    ):
        assert refused.status_code == 409
        assert refused.json()["detail"] == "it is imported, so change it in its own calendar"


async def test_an_unknown_commitment_cant_be_edited(client: httpx.AsyncClient) -> None:
    refused = await client.patch(f"/commitments/{uuid4()}", json={"title": "Seminar"})
    assert refused.status_code == 404


async def skip(client: httpx.AsyncClient, made: dict[str, Any], day: str) -> dict[str, Any]:
    response = await client.put(f"/commitments/{made['id']}/skipped-days/{day}")
    assert response.status_code == 200, response.text
    skipped: dict[str, Any] = response.json()
    return skipped


async def test_one_week_can_be_skipped_and_the_skip_undone(client: httpx.AsyncClient) -> None:
    made = await commit(client)
    assert made["skipped_days"] == []
    days = ("2027-01-09", "2027-01-16", "2027-01-23")
    every_week = [f"{day}T09:00:00Z" for day in days]

    skipped = await skip(client, made, "2027-01-16")
    assert skipped["skipped_days"] == ["2027-01-16"]
    assert skipped["change_number"] > made["change_number"]
    assert await starts(client, *days) == [every_week[0], every_week[2]]
    assert await skip(client, made, "2027-01-16") == skipped

    path = f"/commitments/{made['id']}/skipped-days/2027-01-16"
    undone = (await client.delete(path)).json()
    assert undone["skipped_days"] == []
    assert await starts(client, *days) == every_week
    assert (await client.delete(path)).json() == undone


async def test_a_plan_can_use_the_time_of_a_skipped_week(client: httpx.AsyncClient) -> None:
    made = await commit(client)
    assert (await plan(client, "2027-01-16", "09:00", "10:00")).status_code == 422
    await skip(client, made, "2027-01-16")
    assert (await plan(client, "2027-01-16", "09:00", "10:00")).status_code == 200

    await client.delete(f"/commitments/{made['id']}/skipped-days/2027-01-16")
    assert (await client.get("/day-plans/2027-01-16")).json()["out_of_date"] is True


async def test_a_plan_can_use_the_time_of_an_ended_week(client: httpx.AsyncClient) -> None:
    await commit(client, last_day="2027-01-15")
    assert (await plan(client, "2027-01-16", "09:00", "10:00")).status_code == 200


async def test_skipped_days_are_read_on_the_clock_it_was_added_in(
    client: httpx.AsyncClient,
) -> None:
    # Saturdays at 00:30 in London: still Friday in UTC while it is summer.
    night = {"starts_at": "2027-10-22T23:30:00Z", "ends_at": "2027-10-23T00:30:00Z"}
    made = await commit(client, **night)
    await client.patch("/settings", json={"timezone": "America/New_York"})
    await skip(client, made, "2027-10-30")
    await skip(client, made, "2027-11-06")
    days = ["2027-10-22", "2027-10-29", "2027-11-05", "2027-11-12"]
    assert await starts(client, *days) == ["2027-10-22T23:30:00Z", "2027-11-13T00:30:00Z"]


@pytest.mark.parametrize(
    ("changes", "day", "why"),
    [
        ({}, "2027-01-17", "it doesn't start on 2027-01-17 in Europe/London"),
        ({}, "2027-01-02", "it doesn't start on 2027-01-02 in Europe/London"),
        (
            {"last_day": "2027-01-23"},
            "2027-01-30",
            "it doesn't start on 2027-01-30 in Europe/London",
        ),
        ({"repeats": None}, "2027-01-09", "only a commitment that repeats can skip a week"),
    ],
)
async def test_a_week_it_doesnt_happen_in_cant_be_skipped(
    client: httpx.AsyncClient, changes: dict[str, Any], day: str, why: str
) -> None:
    made = await commit(client, **changes)
    assert message(await client.put(f"/commitments/{made['id']}/skipped-days/{day}")) == why
    assert (await client.get("/commitments")).json() == [made]


@pytest.mark.parametrize(
    ("start", "end", "skipped"),
    [
        # Another weekday, whichever week it now begins in: 11 to 17 January stays skipped.
        ("2027-01-10T09:00:00Z", "2027-01-10T10:00:00Z", "2027-01-17"),
        ("2027-01-06T09:00:00Z", "2027-01-06T10:00:00Z", "2027-01-13"),
        ("2027-01-13T09:00:00Z", "2027-01-13T10:00:00Z", "2027-01-13"),
        ("2027-01-05T09:00:00Z", "2027-01-05T10:00:00Z", "2027-01-12"),
        # It begins some weeks earlier or later: the same date stays skipped.
        ("2026-12-26T09:00:00Z", "2026-12-26T10:00:00Z", "2027-01-16"),
        ("2027-01-16T14:00:00Z", "2027-01-16T15:00:00Z", "2027-01-16"),
    ],
)
async def test_a_skipped_week_stays_skipped_when_the_weekday_changes(
    client: httpx.AsyncClient, start: str, end: str, skipped: str
) -> None:
    made = await commit(client)
    await skip(client, made, "2027-01-16")
    edited = await edit(client, made, starts_at=start, ends_at=end)
    assert edited["skipped_days"] == [skipped]
    assert await starts(client, skipped) == []
    assert await edit(client, made, starts_at=start, ends_at=end) == edited
    back = await edit(client, made, starts_at=LECTURE["starts_at"], ends_at=LECTURE["ends_at"])
    assert back["skipped_days"] == ["2027-01-16"]


async def test_a_skipped_week_stays_the_same_after_several_moves(
    client: httpx.AsyncClient,
) -> None:
    made = await commit(client)
    await skip(client, made, "2027-01-16")
    moves = [
        ("2027-01-13", "2027-01-13"),
        ("2027-01-17", "2027-01-17"),
        ("2027-01-09", "2027-01-16"),
    ]
    for first, skipped in moves:
        times = {"starts_at": f"{first}T09:00:00Z", "ends_at": f"{first}T10:00:00Z"}
        assert (await edit(client, made, **times))["skipped_days"] == [skipped]


async def test_a_commitment_that_stops_repeating_has_no_skipped_days(
    client: httpx.AsyncClient,
) -> None:
    made = await commit(client)
    await skip(client, made, "2027-01-09")
    assert await starts(client, "2027-01-09") == []
    assert (await edit(client, made, repeats=None))["skipped_days"] == []
    assert await starts(client, "2027-01-09") == ["2027-01-09T09:00:00Z"]


async def test_a_skip_is_kept_when_the_create_is_retried(client: httpx.AsyncClient) -> None:
    body = LECTURE | {"id": str(uuid4())}
    made = (await client.post("/commitments", json=body)).json()
    skipped = await skip(client, made, "2027-01-16")
    retried = await client.post("/commitments", json=body)
    assert (retried.status_code, retried.json()) == (200, skipped)


async def test_skipping_an_unknown_commitment_or_a_far_day_is_refused(
    client: httpx.AsyncClient,
) -> None:
    unknown = await client.put(f"/commitments/{uuid4()}/skipped-days/2027-01-16")
    assert unknown.status_code == 404
    made = await commit(client)
    far = await client.put(f"/commitments/{made['id']}/skipped-days/9999-12-31")
    assert far.status_code == 422
