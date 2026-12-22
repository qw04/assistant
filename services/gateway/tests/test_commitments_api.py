"""Keeping fixed commitments, and plans working around them, as a client does."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from gateway.app import create_app
from gateway.settings import Settings

SATURDAY = "/day-plans/2027-01-09"

LECTURE = {
    "title": "Lecture",
    "starts_at": "2027-01-09T09:00:00Z",
    "ends_at": "2027-01-09T10:00:00Z",
}


async def commit(client: httpx.AsyncClient, **changes: Any) -> dict[str, Any]:
    response = await client.post("/commitments", json=LECTURE | changes)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def block(client: httpx.AsyncClient, title: str, start: str, end: str) -> dict[str, str]:
    """A block on Saturday for a new task."""
    body = {"title": title, "duration_minutes": 60}
    task = (await client.post("/tasks", json=body)).json()
    day = "2027-01-09T"
    return {"task_id": task["id"], "starts_at": f"{day}{start}:00Z", "ends_at": f"{day}{end}:00Z"}


async def submit(
    client: httpx.AsyncClient, base_version: int, *blocks: dict[str, str]
) -> httpx.Response:
    body = {"day": "2027-01-09", "base_version": base_version, "blocks": list(blocks)}
    return await client.put(SATURDAY, json=body)


async def times(client: httpx.AsyncClient, day: str) -> list[tuple[str, str]]:
    """When the day's commitments start and end."""
    plan = (await client.get(f"/day-plans/{day}")).json()
    return [(c["starts_at"], c["ends_at"]) for c in plan["commitments"]]


async def test_a_one_off_commitment_shows_in_its_day_only(client: httpx.AsyncClient) -> None:
    made = await commit(client)
    assert made["repeats"] is None
    assert (await client.get("/commitments")).json() == [made]
    assert (await client.get(f"/commitments/{made['id']}")).json() == made

    plan = (await client.get(SATURDAY)).json()
    assert plan["commitments"] == [LECTURE | {"commitment_id": made["id"], "calendar_id": None}]
    assert (plan["version"], plan["out_of_date"]) == (0, False)
    assert await times(client, "2027-01-08") == []
    assert await times(client, "2027-01-16") == []


async def test_a_plan_that_overlaps_a_commitment_is_refused(client: httpx.AsyncClient) -> None:
    await commit(client)
    over = await block(client, "Practise scales", "09:30", "10:30")
    refused = await submit(client, 0, over)
    assert refused.status_code == 422
    assert [(p["loc"][2:], p["msg"]) for p in refused.json()["detail"]] == [
        (
            [0],
            'must not overlap "Lecture", 2027-01-09T09:00:00+00:00 to 2027-01-09T10:00:00+00:00',
        )
    ]
    assert (await client.get(SATURDAY)).json()["version"] == 0

    after = over | {"starts_at": "2027-01-09T10:00:00Z", "ends_at": "2027-01-09T11:00:00Z"}
    assert (await submit(client, 0, after)).status_code == 200


async def test_a_new_commitment_over_a_block_marks_the_day_out_of_date(
    client: httpx.AsyncClient,
) -> None:
    scales = await block(client, "Practise scales", "09:30", "10:30")
    desk = await block(client, "Tidy desk", "11:00", "12:00")
    before = (await submit(client, 0, scales, desk)).json()
    assert (before["out_of_date"], before["out_of_date_reasons"]) == (False, [])

    lecture = await commit(client)
    after = (await client.get(SATURDAY)).json()
    assert after["out_of_date"] is True
    assert after["out_of_date_reasons"] == [
        {
            "reason": "commitment_clash",
            "message": '"Practise scales" overlaps "Lecture"',
            "block_id": before["blocks"][0]["id"],
            "commitment_id": lecture["id"],
        }
    ]
    assert after["blocks"] == before["blocks"]  # nothing moves by itself
    assert after["version"] == before["version"]
    inputs = (await client.get(f"{SATURDAY}/inputs")).json()
    assert inputs["current"] == after

    moved = scales | {"starts_at": "2027-01-09T13:00:00Z", "ends_at": "2027-01-09T14:00:00Z"}
    assert (await submit(client, 1, moved, desk)).json()["out_of_date"] is False


async def test_an_out_of_date_plan_is_refused_if_submitted_again(
    client: httpx.AsyncClient,
) -> None:
    scales = await block(client, "Practise scales", "09:30", "10:30")
    await submit(client, 0, scales)
    await commit(client)
    assert (await submit(client, 1, scales)).status_code == 422
    # A retry of the first request still finds what it saved.
    retry = await submit(client, 0, scales)
    assert (retry.status_code, retry.json()["version"]) == (200, 1)
    assert retry.json()["out_of_date"] is True


async def test_a_clash_with_a_started_block_shows_until_the_block_is_over(
    client: httpx.AsyncClient, clock: Any
) -> None:
    scales = await block(client, "Practise scales", "09:30", "10:30")
    await submit(client, 0, scales)
    clock.now = datetime(2027, 1, 9, 9, 45, tzinfo=UTC)
    await commit(client, starts_at="2027-01-09T10:00:00Z", ends_at="2027-01-09T11:00:00Z")
    assert (await client.get(SATURDAY)).json()["out_of_date"] is True
    # A started block can't be changed, so it doesn't stop the rest being planned.
    desk = await block(client, "Tidy desk", "11:00", "12:00")
    assert (await submit(client, 1, scales, desk)).status_code == 200
    clock.now = datetime(2027, 1, 9, 10, 30, tzinfo=UTC)
    assert (await client.get(SATURDAY)).json()["out_of_date"] is False


async def test_a_weekly_commitment_keeps_its_time_when_the_clocks_change(
    client: httpx.AsyncClient,
) -> None:
    await commit(client, repeats="weekly")
    assert await times(client, "2027-01-02") == []  # the week before it begins
    assert await times(client, "2027-01-10") == []
    winter = [("2027-03-27T09:00:00Z", "2027-03-27T10:00:00Z")]
    summer = [("2027-04-03T08:00:00Z", "2027-04-03T09:00:00Z")]  # 09:00 in London
    assert await times(client, "2027-03-27") == winter
    assert await times(client, "2027-04-03") == summer
    assert await times(client, "2027-11-06") == [("2027-11-06T09:00:00Z", "2027-11-06T10:00:00Z")]


async def test_a_weekly_commitment_stays_right_when_the_owner_changes_time_zone(
    client: httpx.AsyncClient, engine: AsyncEngine, settings: Settings, clock: Any
) -> None:
    body = LECTURE | {"id": str(uuid4()), "repeats": "weekly"}
    lecture = (await client.post("/commitments", json=body)).json()  # 09:00 in London

    in_india = settings.model_copy(update={"owner_timezone": "Asia/Kolkata"})
    app = create_app(in_india, engine=engine, planner_clock=clock)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=client.headers
    ) as indian:
        plan = (await indian.get("/day-plans/2027-04-03")).json()
        assert plan["timezone"] == "Asia/Kolkata"
        # London's clocks have gone forward, so 09:00 there is an hour earlier in India.
        assert await times(indian, "2027-04-03") == [
            ("2027-04-03T08:00:00Z", "2027-04-03T09:00:00Z")
        ]
        retry = await indian.post("/commitments", json=body)
        assert (retry.status_code, retry.json()) == (200, lecture)

        # One added while in India keeps to India's clock, which never changes.
        await commit(
            indian,
            repeats="weekly",
            title="Yoga",
            starts_at="2027-01-09T02:30:00Z",
            ends_at="2027-01-09T03:30:00Z",
        )
    assert ("2027-04-03T02:30:00Z", "2027-04-03T03:30:00Z") in await times(client, "2027-04-03")


async def test_a_repeated_hour_when_the_clocks_go_back_is_not_mixed_up(
    client: httpx.AsyncClient,
) -> None:
    # 01:30 happens twice in London on 31 October 2027; this is the second one.
    second = {"starts_at": "2027-10-31T01:30:00Z", "ends_at": "2027-10-31T02:00:00Z"}
    await commit(client, repeats="weekly", **second)
    assert await times(client, "2027-10-31") == [(second["starts_at"], second["ends_at"])]
    assert await times(client, "2027-11-07") == [("2027-11-07T01:30:00Z", "2027-11-07T02:00:00Z")]
    # The clocks skip 01:30 that day, so it is an hour later.
    assert await times(client, "2028-03-26") == [("2028-03-26T01:30:00Z", "2028-03-26T02:00:00Z")]


async def test_a_time_the_clocks_skip_happens_an_hour_later(client: httpx.AsyncClient) -> None:
    # 01:30 doesn't exist in London on 28 March 2027, so it is 02:30 that week.
    await commit(
        client,
        repeats="weekly",
        starts_at="2027-03-21T01:30:00Z",
        ends_at="2027-03-21T02:15:00Z",
    )
    assert await times(client, "2027-03-28") == [("2027-03-28T01:30:00Z", "2027-03-28T02:15:00Z")]
    assert await times(client, "2027-04-04") == [("2027-04-04T00:30:00Z", "2027-04-04T01:15:00Z")]


async def test_a_plan_and_a_commitment_sent_at_once_never_clash_unnoticed(
    client: httpx.AsyncClient,
) -> None:
    over = await block(client, "Practise scales", "09:30", "10:30")
    answer, _ = await asyncio.gather(submit(client, 0, over), commit(client))
    saved = (await client.get(SATURDAY)).json()
    assert (answer.status_code, saved["version"], saved["out_of_date"]) in [
        (422, 0, False),
        (200, 1, True),
    ]


async def test_a_commitment_past_midnight_shows_in_both_days(client: httpx.AsyncClient) -> None:
    night = {"starts_at": "2027-01-09T22:00:00Z", "ends_at": "2027-01-10T06:00:00Z"}
    await commit(client, repeats="weekly", **night)
    for day in ("2027-01-09", "2027-01-10"):
        assert await times(client, day) == [(night["starts_at"], night["ends_at"])]
    assert await times(client, "2027-01-17") == [("2027-01-16T22:00:00Z", "2027-01-17T06:00:00Z")]


async def test_retrying_with_the_same_id_changes_nothing(client: httpx.AsyncClient) -> None:
    body = LECTURE | {"id": str(uuid4())}
    first = await client.post("/commitments", json=body)
    second = await client.post("/commitments", json=body)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.headers["location"] == f"/commitments/{body['id']}"
    assert second.json() == first.json()
    for changed in ({"title": "Other"}, {"repeats": "weekly"}, {"ends_at": "2027-01-09T11:00:00Z"}):
        assert (await client.post("/commitments", json=body | changed)).status_code == 409


async def test_a_deleted_commitment_is_marked_and_frees_its_time(
    client: httpx.AsyncClient,
) -> None:
    made = await commit(client, repeats="weekly")
    path = f"/commitments/{made['id']}"
    deleted = (await client.delete(path)).json()
    assert (await client.get(path)).json() == deleted
    assert deleted["deleted_at"] is not None
    assert deleted["change_number"] > made["change_number"]
    assert (await client.get("/commitments")).json() == []
    assert await times(client, "2027-01-09") == []
    over = await block(client, "Practise scales", "09:30", "10:30")
    assert (await submit(client, 0, over)).status_code == 200

    assert (await client.delete(path)).json() == deleted


async def test_unknown_commitments_are_404(client: httpx.AsyncClient) -> None:
    assert (await client.get(f"/commitments/{uuid4()}")).status_code == 404
    assert (await client.delete(f"/commitments/{uuid4()}")).status_code == 404


async def test_commitments_need_the_api_token(anon: httpx.AsyncClient) -> None:
    assert (await anon.get("/commitments")).status_code == 401


@pytest.mark.parametrize(
    "bad",
    [
        {"title": ""},
        {"title": "Not storable \x00"},
        {"ends_at": "2027-01-09T09:00:00Z"},
        {"starts_at": "2027-01-09T09:00:00"},
        {"starts_at": "0001-01-01T00:00:00Z"},
        {"ends_at": "9999-12-31T23:59:00Z"},
        {"repeats": "daily"},
        {"repeats": "weekly", "ends_at": "2027-01-16T09:01:00Z"},
        {"timezone": "Europe/London"},
        {"colour": "red"},
    ],
)
async def test_invalid_commitments_are_rejected(
    client: httpx.AsyncClient, bad: dict[str, Any]
) -> None:
    assert (await client.post("/commitments", json=LECTURE | bad)).status_code == 422
