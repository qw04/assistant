"""An owner living through a week with every service running, for the tests of whole weeks.

The week is Monday 22 to Sunday 28 March 2027. The UK clocks go forward on the Sunday.
All times are written as the owner's clock shows them.
"""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any, Self
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_accounts.testing import ADA, signed_in
from assistant_database.engine import make_sessions
from assistant_database.testing import database_url_for_tests
from assistant_events import ReminderDue
from assistant_planner.repeating_store import RepeatingTaskStore
from assistant_planner.store import PlannerStore
from assistant_reminders.store import ReminderStore
from gateway.app import create_app
from gateway.settings import Settings
from planner.loop import ReminderSync, RepeatingTasks
from scheduler.loop import Scheduler

LONDON = ZoneInfo("Europe/London")
DATES = {
    "Sun before": "2027-03-21",
    "Mon": "2027-03-22",
    "Tue": "2027-03-23",
    "Wed": "2027-03-24",
    "Thu": "2027-03-25",
    "Fri": "2027-03-26",
    "Sat": "2027-03-27",
    "Sun": "2027-03-28",
    "Mon after": "2027-03-29",
}
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
STEP = timedelta(minutes=15)  # everything in this week starts on a quarter of an hour

type Json = dict[str, Any]
type Tick = Callable[[], Awaitable[object]]
type PlanLine = tuple[str, str, str]  # a task's title, and when its block starts and ends


def at(day: str, clock: str) -> datetime:
    local = datetime.fromisoformat(f"{DATES[day]}T{clock}").replace(tzinfo=LONDON)
    return local.astimezone(UTC)


def shown(moment: str) -> str:
    return datetime.fromisoformat(moment).astimezone(LONDON).strftime("%H:%M")


class Assistant:
    """The gateway, planner and scheduler on one clock, and an owner who uses the API."""

    def __init__(self, engine: AsyncEngine, images_folder: Path) -> None:
        self.now = at("Sun before", "20:00")
        self.fired: list[ReminderDue] = []
        self.tasks: dict[str, str] = {}  # the id of each task the owner added, by title
        self._sessions = make_sessions(engine)
        settings = Settings(
            database_url=database_url_for_tests(),
            images_folder=images_folder,
        )
        self._app = create_app(settings, engine=engine, planner_clock=self.clock)
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self._app),
            base_url=settings.app_address,
            headers={"Origin": settings.app_address},
        )
        self.start_services()

    def clock(self) -> datetime:
        return self.now

    async def sign_in(self) -> None:
        stores = self._app.state
        cookie = await signed_in(stores.accounts, stores.sign_ins, ADA, self.now)
        self.client.headers["Cookie"] = f"sign_in={cookie}"

    def start_services(self) -> None:
        """Two copies of each background service, as during a deployment. They remember nothing."""

        def both(make: Callable[[], RepeatingTasks | ReminderSync | Scheduler]) -> list[Tick]:
            return [make().tick, make().tick]

        plans, reminders = PlannerStore(self._sessions), ReminderStore(self._sessions)
        repeating = RepeatingTaskStore(self._sessions)
        self._services = [
            both(lambda: RepeatingTasks(repeating, "me", self.clock)),
            both(lambda: ReminderSync(plans, reminders, "me", self.clock)),
            both(lambda: Scheduler(reminders, self._publish, self.clock)),
        ]

    async def _publish(self, event: ReminderDue) -> None:
        self.fired.append(event)

    async def wait_until(self, day: str, clock: str) -> None:
        """Let time pass, with the services working all the while."""
        end = at(day, clock)
        assert end >= self.now
        while True:
            for copies in self._services:
                await asyncio.gather(*(tick() for tick in copies))
            if self.now == end:
                return
            self.now = min(self.now + STEP, end)

    async def send(
        self, method: str, path: str, body: Json | None = None, expect: int = 200
    ) -> Any:
        response = await self.client.request(method, path, json=body)
        assert response.status_code == expect, response.text
        return response.json()

    async def read(self, path: str) -> Any:
        return await self.send("GET", path)

    async def add_task(self, title: str, minutes: int | None, **details: Any) -> None:
        body = {"id": str(uuid4()), "title": title, "duration_minutes": minutes} | details
        self.tasks[title] = (await self.send("POST", "/tasks", body, expect=201))["id"]

    async def add_commitment(
        self, title: str, day: str, start: str, end: str, **details: Any
    ) -> None:
        times = {"starts_at": at(day, start).isoformat(), "ends_at": at(day, end).isoformat()}
        await self.send("POST", "/commitments", {"title": title} | times | details, expect=201)

    async def day(self, day: str) -> Json:
        plan: Json = await self.read(f"/day-plans/{DATES[day]}")
        return plan

    async def task_id(self, title: str, day: str) -> str:
        """The task with this title, or the one that a repeating task added for this day."""
        if title in self.tasks:
            return self.tasks[title]
        [found] = [
            task["id"]
            for task in await self.read("/tasks")
            if (task["title"], task["occurs_on"]) == (title, DATES[day])
        ]
        return str(found)

    async def plan(
        self, day: str, *lines: PlanLine, base_version: int | None = None, expect: int = 200
    ) -> Any:
        """Submit a plan written by hand, made from the day's current version unless told."""
        if base_version is None:
            base_version = (await self.day(day))["version"]
        blocks = [
            {
                "task_id": await self.task_id(title, day),
                "starts_at": at(day, start).isoformat(),
                "ends_at": at(day, end).isoformat(),
            }
            for title, start, end in lines
        ]
        body = {"day": DATES[day], "base_version": base_version, "blocks": blocks}
        return await self.send("PUT", f"/day-plans/{DATES[day]}", body, expect)

    async def check_in(self, day: str, start: str, outcome: str, minutes: int | None) -> None:
        [block] = [b for b in (await self.day(day))["blocks"] if shown(b["starts_at"]) == start]
        body = {"outcome": outcome, "actual_minutes": minutes}
        await self.send("PUT", f"/blocks/{block['id']}/check-in", body)

    async def finish(self, title: str, day: str) -> None:
        await self.send("POST", f"/tasks/{await self.task_id(title, day)}/complete")

    async def out_of_date(self, day: str) -> list[str]:
        plan = await self.day(day)
        assert plan["out_of_date"] is bool(plan["out_of_date_reasons"])
        return [reason["message"] for reason in plan["out_of_date_reasons"]]

    async def attention(self) -> dict[str, list[str]]:
        return {item["task"]["title"]: item["reasons"] for item in await self.read("/attention")}

    async def end_day(self, day: str) -> None:
        """Every task is still there, and one that needs time is asked about, not forgotten."""
        await self.wait_until(day, "22:00")
        listed = {task["id"]: task for task in await self.read("/tasks")}
        assert set(self.tasks.values()) <= listed.keys()
        asked = {item["task"]["id"] for item in await self.read("/attention")}
        for task in listed.values():
            is_due = task["occurs_on"] in (None, DATES[day])
            if task["status"] == "open" and is_due and task["unplanned_minutes"] != 0:
                assert task["id"] in asked, task

    async def live(self, *days: Callable[[Self], Awaitable[None]]) -> None:
        """Live each day of the week, up to the Monday morning after it."""
        for day, live_day in zip(DAYS, days, strict=True):
            self.start_services()  # they were restarted overnight
            await live_day(self)
            await self.end_day(day)
        await self.wait_until("Mon after", "08:00")


def real_time(block: Json) -> str:
    """What really happened to a block, beside its plan."""
    if block["check_in"] is None:
        return "no answer"
    if block["check_in"]["outcome"] == "didnt_start":
        return "didn't start"
    planned = block["planned_minutes"]
    return f"planned {planned} min, took {planned + block['minutes_over']}"


async def day_view(me: Assistant, day: str) -> list[str]:
    plan = await me.day(day)
    lines = [(b["starts_at"], b["ends_at"], b["title"], real_time(b)) for b in plan["blocks"]]
    lines += [(c["starts_at"], c["ends_at"], c["title"], "fixed") for c in plan["commitments"]]
    lines += [(r["due_at"], r["due_at"], r["title"], "reminder") for r in plan["reminders"]]
    return [
        f"{shown(start)}-{shown(end)} {title}: {what}" for start, end, title, what in sorted(lines)
    ]


def changes(before: Sequence[Json], after: Sequence[Json]) -> list[str]:
    """The blocks that one version took out of the day and put into it."""
    old, new = {b["id"] for b in before}, {b["id"] for b in after}
    return [f"-{shown(b['starts_at'])} {b['title']}" for b in before if b["id"] not in new] + [
        f"+{shown(b['starts_at'])} {b['title']}" for b in after if b["id"] not in old
    ]


async def plan_history(me: Assistant, day: str) -> list[tuple[str, list[str]]]:
    versions: list[Json] = await me.read(f"/day-plans/{DATES[day]}/versions")
    assert [v["version"] for v in versions] == list(range(1, len(versions) + 1))
    blocks: list[list[Json]] = [[], *(version["blocks"] for version in versions)]
    return [
        (version["reason"], changes(before, after))
        for version, (before, after) in zip(versions, pairwise(blocks), strict=True)
    ]
