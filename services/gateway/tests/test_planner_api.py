"""Adding tasks, and submitting and reading day plans, as a client does."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_planner.store import PlannerStore
from gateway.app import create_app
from gateway.schemas import PlanningInputsOut
from gateway.settings import Settings

SATURDAY = "/day-plans/2027-01-09"
SUNDAY = "/day-plans/2027-01-10"


async def add(client: httpx.AsyncClient, title: str, minutes: int, **extra: Any) -> dict[str, Any]:
    response = await client.post(
        "/tasks", json={"title": title, "duration_minutes": minutes} | extra
    )
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def blocks(client: httpx.AsyncClient, path: str) -> list[tuple[str, str, str]]:
    """(title, start, end) of each block; London is on UTC in January."""
    plan = (await client.get(path)).json()
    return [(b["title"], b["starts_at"][11:16], b["ends_at"][11:16]) for b in plan["blocks"]]


def block(task: dict[str, Any], start: str, end: str) -> dict[str, str]:
    day = "2027-01-09T"
    return {"task_id": task["id"], "starts_at": f"{day}{start}:00Z", "ends_at": f"{day}{end}:00Z"}


async def submit(
    client: httpx.AsyncClient, base_version: int, *submitted: dict[str, str], path: str = SATURDAY
) -> httpx.Response:
    body = {"day": path[-10:], "base_version": base_version, "blocks": list(submitted)}
    return await client.put(path, json=body)


async def test_a_new_task_waits_until_a_plan_includes_it(client: httpx.AsyncClient) -> None:
    task = await add(client, "Practise scales", 60)
    assert task["unplanned_minutes"] == 60
    assert await blocks(client, SATURDAY) == []

    plan = (await submit(client, 0, block(task, "09:00", "10:00"))).json()
    [planned] = plan["blocks"]
    assert (planned["task_id"], planned["title"]) == (task["id"], "Practise scales")
    assert planned["starts_at"] == "2027-01-09T09:00:00Z"
    assert planned["ends_at"] == "2027-01-09T10:00:00Z"
    assert (plan["day"], plan["timezone"]) == ("2027-01-09", "Europe/London")
    assert (plan["version"], plan["reason"]) == (1, "submitted")
    assert (await client.get(f"/tasks/{task['id']}")).json()["unplanned_minutes"] == 0


async def test_a_day_with_nothing_planned_is_empty(client: httpx.AsyncClient) -> None:
    response = await client.get(SATURDAY)
    assert response.status_code == 200
    assert response.json() == {
        "day": "2027-01-09",
        "timezone": "Europe/London",
        "version": 0,
        "reason": None,
        "change_number": None,
        "blocks": [],
        "out_of_date": False,
        "out_of_date_reasons": [],
        "commitments": [],
        "all_day_events": [],
        "reminders": [],
        "blocks_of_other_days": [],
    }


async def test_every_task_links_to_an_entry(client: httpx.AsyncClient) -> None:
    quick = await add(client, "Practise scales", 60)
    entry = await client.get(f"/entries/{quick['entry_id']}")
    assert entry.json()["text"] == "Practise scales"

    written = (await client.post("/entries", json={"text": "Lesson went well. Book more."})).json()
    linked = await add(client, "Book lessons", 25, entry_id=written["id"])
    assert linked["entry_id"] == written["id"]

    body = {"title": "Lost", "duration_minutes": 25, "entry_id": str(uuid4())}
    refused = await client.post("/tasks", json=body)
    assert refused.status_code == 422
    assert refused.json()["detail"] == "entry_id is not one of your entries"
    assert len((await client.get("/tasks")).json()) == 2


async def test_retrying_with_the_same_id_changes_nothing(client: httpx.AsyncClient) -> None:
    body = {"id": str(uuid4()), "title": "Practise scales", "duration_minutes": 60}
    first = await client.post("/tasks", json=body)
    second = await client.post("/tasks", json=body)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == body["id"]
    assert second.json() == first.json()
    assert len((await client.get("/tasks")).json()) == 1

    for changed in ({"title": "Other"}, {"duration_minutes": 61}):
        assert (await client.post("/tasks", json=body | changed)).status_code == 409


async def test_a_refused_task_leaves_no_entry_behind(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    entry = (await client.post("/entries", json={"text": "Lesson went well"})).json()
    body = {"id": str(uuid4()), "title": "Practise scales", "duration_minutes": 60}
    await client.post("/tasks", json=body | {"entry_id": entry["id"]})
    assert (await client.post("/tasks", json=body)).status_code == 409
    # Entries can't be listed over HTTP yet, so count them in the database.
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM journal.entries")) == 1


async def test_a_title_can_be_corrected_after_a_failed_attempt(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = {"id": str(uuid4()), "title": "Practise scals", "duration_minutes": 60}
    with monkeypatch.context() as patch:
        patch.setattr(PlannerStore, "add_task", AsyncMock(side_effect=ConnectionError))
        with pytest.raises(ConnectionError):  # the entry is saved, the task is not
            await client.post("/tasks", json=body)

    task = await client.post("/tasks", json=body | {"title": "Practise scales"})
    assert task.status_code == 201
    entry = (await client.get(f"/entries/{task.json()['entry_id']}")).json()
    assert entry["text"] == "Practise scales"


async def test_entries_accept_client_made_ids(client: httpx.AsyncClient) -> None:
    body = {"id": str(uuid4()), "text": "Lesson went well"}
    first = await client.post("/entries", json=body)
    second = await client.post("/entries", json=body)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.headers["location"] == f"/entries/{body['id']}"
    assert second.json() == first.json()
    assert (await client.post("/entries", json=body | {"text": "Other"})).status_code == 409


async def test_records_carry_a_change_number_and_a_deleted_marker(
    client: httpx.AsyncClient,
) -> None:
    first = await add(client, "Practise scales", 60)
    second = await add(client, "Tidy desk", 30)
    plan = (await submit(client, 0, block(first, "09:00", "10:00"))).json()
    dropped = (await submit(client, 1)).json()
    entry = (await client.get(f"/entries/{first['entry_id']}")).json()
    assert second["change_number"] > first["change_number"] > 0
    assert dropped["change_number"] > plan["change_number"] > second["change_number"]
    for record in (first, second, entry, *plan["blocks"]):
        assert record["change_number"] > 0
        assert record["deleted_at"] is None


@pytest.mark.parametrize(
    "bad",
    [
        {"title": "", "duration_minutes": 30},
        {"title": "Not storable \x00", "duration_minutes": 30},
        {"title": "Zero", "duration_minutes": 0},
        {"title": "Too long", "duration_minutes": 6001},
        {"title": "Unknown field", "duration_minutes": 30, "colour": "red"},
    ],
)
async def test_invalid_tasks_are_rejected(client: httpx.AsyncClient, bad: dict[str, Any]) -> None:
    assert (await client.post("/tasks", json=bad)).status_code == 422


async def test_unknown_records_are_404(client: httpx.AsyncClient) -> None:
    assert (await client.get(f"/tasks/{uuid4()}")).status_code == 404
    assert (await client.get(f"/entries/{uuid4()}")).status_code == 404


@pytest.mark.parametrize("path", ["/tasks", "/entries/x", SATURDAY])
async def test_the_planner_needs_the_api_token(anon: httpx.AsyncClient, path: str) -> None:
    assert (await anon.get(path)).status_code == 401


async def test_a_submitted_plan_replaces_the_day(client: httpx.AsyncClient) -> None:
    scales = await add(client, "Practise scales", 60)
    desk = await add(client, "Tidy desk", 30)
    before = (
        await submit(client, 0, block(scales, "09:00", "10:00"), block(desk, "10:10", "10:40"))
    ).json()

    response = await submit(
        client, 1, block(scales, "18:00", "19:00"), block(desk, "10:10", "10:40")
    )
    assert response.status_code == 200, response.text
    plan = response.json()
    assert (plan["version"], plan["reason"]) == (2, "submitted")
    assert await blocks(client, SATURDAY) == [
        ("Tidy desk", "10:10", "10:40"),
        ("Practise scales", "18:00", "19:00"),
    ]
    assert plan["blocks"][0]["id"] == before["blocks"][1]["id"]  # it stayed put
    assert plan["blocks"][1]["id"] != before["blocks"][0]["id"]  # a moved block is a new block


async def test_leaving_a_task_out_leaves_its_time_unplanned(client: httpx.AsyncClient) -> None:
    task = await add(client, "Practise scales", 60)
    await submit(client, 0, block(task, "09:00", "10:00"))
    assert (await submit(client, 1)).json()["blocks"] == []
    assert (await client.get(f"/tasks/{task['id']}")).json()["unplanned_minutes"] == 60


async def test_submitting_the_same_plan_again_changes_nothing(client: httpx.AsyncClient) -> None:
    task = await add(client, "Practise scales", 60)
    moved = block(task, "18:00", "19:00")
    first = await submit(client, 0, moved)
    again = await submit(client, 0, moved)
    assert again.status_code == 200
    assert again.json() == first.json()
    assert (await submit(client, 1, moved)).json() == first.json()


async def test_a_plan_made_from_an_old_version_is_refused(client: httpx.AsyncClient) -> None:
    task = await add(client, "Practise scales", 60)
    await submit(client, 0, block(task, "09:00", "10:00"))
    stale = await submit(client, 0, block(task, "18:00", "19:00"))
    assert stale.status_code == 409
    assert stale.json()["detail"] == "the day plan is now at version 1"
    assert await blocks(client, SATURDAY) == [("Practise scales", "09:00", "10:00")]


async def test_two_plans_submitted_at_once_cannot_both_be_saved(client: httpx.AsyncClient) -> None:
    task = await add(client, "Practise scales", 60)
    answers = await asyncio.gather(
        submit(client, 0, block(task, "18:00", "19:00")),
        submit(client, 0, block(task, "19:00", "20:00")),
    )
    assert sorted(a.status_code for a in answers) == [200, 409]


async def test_every_problem_is_reported_and_nothing_is_saved(client: httpx.AsyncClient) -> None:
    task = await add(client, "Practise scales", 60)
    unknown = {"id": str(uuid4())}
    response = await submit(
        client,
        0,
        block(task, "08:30", "09:30"),
        block(task, "09:35", "10:05"),
        block(unknown, "20:30", "21:30"),
        block(task, "12:00", "11:00"),
        {**block(task, "14:00", "14:30"), "ends_at": "2027-01-09T14:30:20Z"},
        block(task, "15:00", "17:00"),
        block(task, "15:10", "15:20"),
        block(task, "16:00", "16:30"),
    )
    assert response.status_code == 422
    too_close = "must start at least 10 minutes after a block"
    hours = "must be inside planning hours, 2027-01-09T09:00:00+00:00 to 2027-01-09T21:00:00+00:00"
    assert [(p["loc"][2:], p["msg"]) for p in response.json()["detail"]] == [
        ([0], hours),
        ([2], "task_id is not one of your tasks"),
        ([2], hours),
        ([3], "must end after it starts"),
        ([4], "must start and end on a whole minute"),
        ([5], "must be at most 90 minutes long"),
        ([6], "must be at least 25 minutes long"),
        ([1], too_close),
        ([6], too_close),
        ([7], too_close),  # a clash with block 5, though block 6 is nearer
    ]
    assert (await client.get(SATURDAY)).json()["version"] == 0


def on_sunday(saturday: dict[str, str]) -> dict[str, str]:
    return {key: value.replace("-09T", "-10T") for key, value in saturday.items()}


async def test_a_short_block_is_fine_when_the_task_has_no_more_left(
    client: httpx.AsyncClient,
) -> None:
    task = await add(client, "Write essay", 70)
    assert (await submit(client, 0, block(task, "09:00", "10:00"))).status_code == 200
    left = on_sunday(block(task, "09:00", "09:10"))
    assert (await submit(client, 0, left, path=SUNDAY)).status_code == 200


async def test_a_missed_task_can_be_planned_again(client: httpx.AsyncClient, clock: Any) -> None:
    task = await add(client, "Practise scales", 60)
    await submit(client, 0, block(task, "09:00", "10:00"))
    clock.now = datetime(2027, 1, 10, 6, 0, tzinfo=UTC)
    again = await submit(client, 0, on_sunday(block(task, "09:00", "10:00")), path=SUNDAY)
    assert again.status_code == 200
    assert (await client.get(f"/tasks/{task['id']}")).json()["unplanned_minutes"] == 0


async def test_everything_needed_to_plan_a_day_is_read_in_one_step(
    client: httpx.AsyncClient,
) -> None:
    planned = await add(client, "Practise scales", 60)
    waiting = await add(client, "Tidy desk", 30)
    await submit(client, 0, block(planned, "09:00", "10:00"))
    await client.post("/reminders", json={"title": "Bins out", "due_at": "2027-01-09T19:00:00Z"})

    inputs = (await client.get(f"{SATURDAY}/inputs")).json()
    assert inputs["current"] == (await client.get(SATURDAY)).json()
    assert [r["title"] for r in inputs["current"]["reminders"]] == ["Bins out"]
    assert inputs["waiting_tasks"] == [waiting]
    assert inputs["rules"] == {
        "hours_start": "2027-01-09T09:00:00Z",
        "hours_end": "2027-01-09T21:00:00Z",
        "break_minutes": 10,
        "min_block_minutes": 25,
        "max_block_minutes": 90,
    }


async def test_with_nothing_plugged_in_no_day_can_be_planned_for_you(
    client: httpx.AsyncClient,
) -> None:
    await add(client, "Practise scales", 60)
    response = await client.post(f"{SATURDAY}/plan")
    assert response.status_code == 503
    assert response.json()["detail"] == "nothing is set up to plan days yet"
    assert (await client.get(SATURDAY)).json()["version"] == 0


async def test_plugged_in_code_plans_the_day(
    client: httpx.AsyncClient, engine: AsyncEngine, settings: Settings, clock: Any
) -> None:
    await add(client, "Practise scales", 60)

    async def stand_in(inputs: PlanningInputsOut) -> object:
        [task] = inputs.waiting_tasks
        return {
            "day": inputs.current.day,
            "base_version": inputs.current.version,
            "blocks": [block({"id": str(task.id)}, "14:00", "15:00")],
        }

    app = create_app(settings, engine=engine, planner_clock=clock, day_planner=stand_in)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=client.headers
    ) as plugged:
        response = await plugged.post(f"{SATURDAY}/plan")
    assert response.status_code == 200, response.text
    assert response.json() == (await client.get(SATURDAY)).json()
    assert await blocks(client, SATURDAY) == [("Practise scales", "14:00", "15:00")]


@pytest.mark.parametrize(
    ("answer", "status", "loc"),
    [
        (ConnectionError("no answer"), 502, None),
        ("a nice day out", 422, ["body"]),
        ({"day": "2027-01-09", "blocks": []}, 422, ["body", "base_version"]),
        ({"day": "2027-01-10", "base_version": 1, "blocks": []}, 422, ["body", "day"]),
        (
            {
                "day": "2027-01-09",
                "base_version": 1,
                "blocks": [block({"id": str(uuid4())}, "05:00", "06:00")],
            },
            422,
            ["body", "blocks", 0],
        ),
        ({"day": "2027-01-09", "base_version": 0, "blocks": []}, 409, None),
    ],
)
async def test_planning_code_that_fails_or_errs_leaves_the_plan_alone(
    client: httpx.AsyncClient,
    engine: AsyncEngine,
    settings: Settings,
    clock: Any,
    answer: object,
    status: int,
    loc: list[str | int] | None,
) -> None:
    task = await add(client, "Practise scales", 60)
    before = (await submit(client, 0, block(task, "09:00", "10:00"))).json()

    app = create_app(
        settings, engine=engine, planner_clock=clock, day_planner=AsyncMock(side_effect=[answer])
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=client.headers
    ) as plugged:
        response = await plugged.post(f"{SATURDAY}/plan")
    assert response.status_code == status
    if loc is not None:
        assert response.json()["detail"][0]["loc"] == loc
    assert (await client.get(SATURDAY)).json() == before


async def test_a_block_that_has_started_cannot_be_changed(
    client: httpx.AsyncClient, clock: Any
) -> None:
    scales = await add(client, "Practise scales", 60)
    desk = await add(client, "Tidy desk", 30)
    await submit(client, 0, block(scales, "09:00", "10:00"), block(desk, "10:10", "10:40"))
    clock.now = datetime(2027, 1, 9, 9, 30, tzinfo=UTC)
    gone = await submit(client, 1, block(desk, "18:00", "18:30"))
    assert [p["msg"] for p in gone.json()["detail"]] == [
        "the block that started at 2027-01-09T09:00:00+00:00 must stay"
    ]
    past = await submit(client, 1, block(scales, "09:00", "10:00"), block(desk, "09:20", "09:30"))
    assert "must not start in the past" in [p["msg"] for p in past.json()["detail"]]
    kept = await submit(client, 1, block(scales, "09:00", "10:00"), block(desk, "18:00", "18:30"))
    assert kept.status_code == 200


async def test_quick_reminders_show_in_the_day_and_take_no_time(client: httpx.AsyncClient) -> None:
    for title, due in [
        ("Bins out", "2027-01-09T09:30:00Z"),
        ("Midnight snack", "2027-01-10T00:00:00Z"),  # already Sunday
        ("Changed my mind", "2027-01-09T12:00:00Z"),
    ]:
        made = await client.post("/reminders", json={"title": title, "due_at": due})
    await client.post(f"/reminders/{made.json()['id']}/cancel")
    task = await add(client, "Practise scales", 60)

    plan = (await submit(client, 0, block(task, "09:00", "10:00"))).json()
    assert [(r["title"], r["block_id"]) for r in plan["reminders"]] == [("Bins out", None)]
    assert len(plan["blocks"]) == 1  # the reminder at 09:30 didn't get in its way


async def test_planning_hours_follow_the_clock_change(client: httpx.AsyncClient) -> None:
    summer = (await client.get("/day-plans/2027-03-28/inputs")).json()  # clocks go forward
    assert summer["rules"]["hours_start"] == "2027-03-28T08:00:00Z"


@pytest.mark.parametrize("day", ["0001-01-01", "9999-12-01", "someday"])
async def test_days_that_cannot_be_planned_are_refused(client: httpx.AsyncClient, day: str) -> None:
    assert (await client.get(f"/day-plans/{day}")).status_code == 422


@pytest.mark.parametrize(
    "bad",
    [
        {"day": "2027-01-09", "blocks": []},
        {"day": "2027-01-10", "base_version": 0, "blocks": []},
        {"base_version": 0, "blocks": []},
        {"day": "2027-01-09", "base_version": -1, "blocks": []},
        {"day": "2027-01-09", "base_version": 0, "blocks": [{"task_id": str(uuid4())}]},
        {
            "day": "2027-01-09",
            "base_version": 0,
            "blocks": [
                {
                    "task_id": str(uuid4()),
                    "starts_at": "2027-01-09T09:00:00",
                    "ends_at": "2027-01-09T10:00:00",
                }
            ],
        },
        {
            "day": "2027-01-09",
            "base_version": 0,
            "blocks": [
                {
                    "task_id": str(uuid4()),
                    "starts_at": "0001-01-01T00:00:00+05:00",
                    "ends_at": "9999-12-31T23:59:00-05:00",
                }
            ],
        },
    ],
)
async def test_malformed_plans_are_rejected(client: httpx.AsyncClient, bad: dict[str, Any]) -> None:
    assert (await client.put(SATURDAY, json=bad)).status_code == 422
