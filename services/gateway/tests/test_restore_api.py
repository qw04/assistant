"""Undoing a day plan by restoring an earlier version, as a client does."""

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

SATURDAY = "/day-plans/2027-01-09"


async def add(client: httpx.AsyncClient, title: str) -> dict[str, Any]:
    response = await client.post("/tasks", json={"title": title, "duration_minutes": 60})
    assert response.status_code == 201, response.text
    task: dict[str, Any] = response.json()
    return task


async def submit(
    client: httpx.AsyncClient, version: int, *blocks: tuple[dict[str, Any], str, str]
) -> httpx.Response:
    """London is on UTC in January."""
    day = "2027-01-09"
    sent = [
        {"task_id": task["id"], "starts_at": f"{day}T{start}:00Z", "ends_at": f"{day}T{end}:00Z"}
        for task, start, end in blocks
    ]
    return await client.put(SATURDAY, json={"day": day, "base_version": version, "blocks": sent})


async def restore(client: httpx.AsyncClient, version: int, base: int) -> httpx.Response:
    return await client.post(f"{SATURDAY}/restore", json={"version": version, "base_version": base})


def times(plan: dict[str, Any]) -> list[tuple[str, str]]:
    return [(b["title"], b["starts_at"][11:16]) for b in plan["blocks"]]


async def test_an_earlier_version_comes_back_as_a_new_one(client: httpx.AsyncClient) -> None:
    scales, desk = await add(client, "Scales"), await add(client, "Desk")
    first = (await submit(client, 0, (scales, "09:00", "10:00"), (desk, "11:00", "12:00"))).json()
    second = (await submit(client, 1, (scales, "15:00", "16:00"), (desk, "11:00", "12:00"))).json()

    response = await restore(client, 1, base=2)
    assert response.status_code == 200, response.text
    restored = response.json()
    assert (restored["version"], restored["reason"]) == (3, "restored")
    assert times(restored) == [("Scales", "09:00"), ("Desk", "11:00")]
    assert restored["blocks"][1]["id"] == second["blocks"][0]["id"]  # it never left
    # The dropped block's reminder was cancelled, so it comes back as a new block.
    assert restored["blocks"][0]["id"] != first["blocks"][0]["id"]
    assert (await client.get(SATURDAY)).json() == restored

    undone = (await restore(client, 2, base=3)).json()
    assert (undone["version"], times(undone)) == (4, [("Desk", "11:00"), ("Scales", "15:00")])


async def test_every_version_can_be_looked_at(client: httpx.AsyncClient) -> None:
    assert (await client.get(f"{SATURDAY}/versions")).json() == []
    scales = await add(client, "Scales")
    await submit(client, 0, (scales, "09:00", "10:00"))
    await submit(client, 1, (scales, "15:00", "16:00"))
    await client.post(f"/tasks/{scales['id']}/cancel")
    versions = (await client.get(f"{SATURDAY}/versions")).json()
    assert [(v["version"], v["reason"], times(v)) for v in versions] == [
        (1, "submitted", [("Scales", "09:00")]),
        (2, "submitted", [("Scales", "15:00")]),
        (3, "task_cancelled", []),
    ]
    assert all(v["created_at"] for v in versions)


async def test_blocks_that_started_stay_as_they_are(client: httpx.AsyncClient, clock: Any) -> None:
    scales, desk, essay = [await add(client, t) for t in ("Scales", "Desk", "Essay")]
    await submit(
        client, 0, (scales, "09:00", "10:00"), (desk, "11:00", "12:00"), (essay, "14:00", "15:00")
    )
    second = (await submit(client, 1, (essay, "09:00", "10:00"), (scales, "16:00", "17:00"))).json()
    clock.now = datetime(2027, 1, 9, 9, 30, tzinfo=UTC)

    restored = (await restore(client, 1, base=2)).json()
    # Essay started at 09:00, so it stays; Scales can't go back to 09:00, which has passed.
    assert times(restored) == [("Essay", "09:00"), ("Desk", "11:00"), ("Essay", "14:00")]
    assert restored["blocks"][0] == second["blocks"][0]


async def test_a_restored_version_must_pass_the_same_checks(
    client: httpx.AsyncClient, clock: Any
) -> None:
    scales, desk, essay = [await add(client, t) for t in ("Scales", "Desk", "Essay")]
    await submit(
        client, 0, (scales, "09:35", "10:35"), (desk, "11:00", "12:00"), (essay, "14:00", "15:00")
    )
    before = (await submit(client, 1, (essay, "09:00", "10:00"), (scales, "16:00", "17:00"))).json()
    await client.post(f"/blocks/{before['blocks'][1]['id']}/pin")
    await client.post(f"/tasks/{desk['id']}/cancel")
    lecture = {
        "title": "Lecture",
        "starts_at": "2027-01-09T14:30:00Z",
        "ends_at": "2027-01-09T15:30:00Z",
    }
    await client.post("/commitments", json=lecture)
    clock.now = datetime(2027, 1, 9, 9, 30, tzinfo=UTC)

    refused = await restore(client, 1, base=2)
    assert refused.status_code == 422
    assert [(p["loc"], p["msg"]) for p in refused.json()["detail"]] == [
        (["body", "version"], message)
        for message in (
            "the block pinned at 2027-01-09T16:00:00+00:00 must stay",
            "the block at 2027-01-09T11:00:00+00:00 must be for an open task, "
            "and this one is cancelled",
            'the block at 2027-01-09T14:00:00+00:00 must not overlap "Lecture", '
            "2027-01-09T14:30:00+00:00 to 2027-01-09T15:30:00+00:00",
            "the block at 2027-01-09T09:35:00+00:00 must start at least 10 minutes after a block",
        )
    ]
    after = (await client.get(SATURDAY)).json()
    assert (after["version"], times(after)) == (2, times(before))


async def test_a_restored_version_must_fit_around_imported_events(
    client: httpx.AsyncClient,
) -> None:
    scales = await add(client, "Scales")
    await submit(client, 0, (scales, "09:00", "10:00"))
    await submit(client, 1, (scales, "15:00", "16:00"))
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "BEGIN:VEVENT",
        "UID:dentist",
        "DTSTART:20270109T093000Z",
        "DTEND:20270109T103000Z",
        "SUMMARY:Dentist",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    file = "".join(f"{line}\r\n" for line in lines).encode()
    added = await client.post("/calendars/file", params={"name": "Mine"}, content=file)
    assert added.status_code == 201, added.text

    refused = await restore(client, 1, base=2)
    assert refused.status_code == 422
    assert [p["msg"] for p in refused.json()["detail"]] == [
        'the block at 2027-01-09T09:00:00+00:00 must not overlap "Dentist", '
        "2027-01-09T09:30:00+00:00 to 2027-01-09T10:30:00+00:00"
    ]


async def test_restoring_again_changes_nothing(client: httpx.AsyncClient) -> None:
    scales = await add(client, "Scales")
    await submit(client, 0, (scales, "09:00", "10:00"))
    await submit(client, 1, (scales, "15:00", "16:00"))
    restored = await restore(client, 1, base=2)
    retried = await restore(client, 1, base=2)
    assert (retried.status_code, retried.json()) == (200, restored.json())
    assert (await restore(client, 3, base=3)).json() == restored.json()


async def test_a_restore_from_an_old_view_is_refused(client: httpx.AsyncClient) -> None:
    scales = await add(client, "Scales")
    await submit(client, 0, (scales, "09:00", "10:00"))
    await submit(client, 1, (scales, "15:00", "16:00"))
    stale = await restore(client, 1, base=1)
    assert stale.status_code == 409
    assert stale.json()["detail"] == "the day plan is now at version 2"


async def test_a_restore_and_a_new_plan_cannot_both_build_on_one_version(
    client: httpx.AsyncClient,
) -> None:
    scales = await add(client, "Scales")
    await submit(client, 0, (scales, "09:00", "10:00"))
    await submit(client, 1, (scales, "15:00", "16:00"))
    answers = await asyncio.gather(
        restore(client, 1, base=2), submit(client, 2, (scales, "18:00", "19:00"))
    )
    assert sorted(a.status_code for a in answers) == [200, 409]
    assert len((await client.get(f"{SATURDAY}/versions")).json()) == 3


async def test_only_a_version_that_exists_can_be_restored(client: httpx.AsyncClient) -> None:
    missing = await restore(client, 1, base=0)
    assert (missing.status_code, missing.json()["detail"]) == (404, "the day has no version 1")


@pytest.mark.parametrize("bad", [{}, {"version": 1}, {"version": 0, "base_version": 1}])
async def test_malformed_restores_are_rejected(
    client: httpx.AsyncClient, bad: dict[str, Any]
) -> None:
    assert (await client.post(f"{SATURDAY}/restore", json=bad)).status_code == 422


async def test_restoring_settles_a_missed_block(client: httpx.AsyncClient, clock: Any) -> None:
    scales, desk = await add(client, "Scales"), await add(client, "Desk")
    await submit(client, 0, (scales, "09:00", "10:00"), (desk, "14:00", "15:00"))
    plan = (await submit(client, 1, (scales, "09:00", "10:00"), (desk, "16:00", "17:00"))).json()
    clock.now = datetime(2027, 1, 9, 10, tzinfo=UTC)
    missed = {"outcome": "didnt_start"}
    await client.put(f"/blocks/{plan['blocks'][0]['id']}/check-in", json=missed)
    assert (await restore(client, 1, base=2)).status_code == 409  # made without seeing that
    restored = (await restore(client, 1, base=3)).json()
    assert restored["out_of_date"] is False
    assert restored["blocks"][0]["check_in"]["outcome"] == "didnt_start"


async def test_restoring_needs_the_api_token(anon: httpx.AsyncClient) -> None:
    assert (await restore(anon, 1, base=1)).status_code == 401
    assert (await anon.get(f"{SATURDAY}/versions")).status_code == 401
