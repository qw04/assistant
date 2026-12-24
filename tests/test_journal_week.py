"""A whole week of writing in the journal, with every service running.

What the entries lead to is planned together with tasks added directly. Nothing reads
entries or plans days yet (ADR 0007, 0012), so readings and plans are written by hand.
"""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.simulated_week import DATES, DAYS, Assistant, Json, at, day_view, plan_history

PHOTO = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00 the marked page"


def found_action(sentence: str, title: str, *, add_now: bool = False, **details: Any) -> Json:
    """One action of a reading: a quick reminder if it has a `due_at`, or else a task."""
    kind = "reminder" if "due_at" in details else "task"
    return {
        "sentence": sentence,
        "details": {"kind": kind, "title": title} | details,
        "add_now": add_now,
    }


class JournalOwner(Assistant):
    """An owner who writes entries, and the hand that writes their readings."""

    def __init__(self, engine: AsyncEngine, images_folder: Path) -> None:
        super().__init__(engine, images_folder)
        self.entries: dict[str, str] = {}  # the id of each entry, by a short name
        self.actions: dict[str, str] = {}  # the id of each action, by the title it was found with
        self.categories: dict[str, str] = {}

    async def write(self, name: str, text: str, priority: str | None = None) -> None:
        self.entries[name] = (await self.send("POST", "/entries", {"text": text}, 201))["id"]
        if priority is not None:
            path = f"/entries/{self.entries[name]}/add-ons/priority"
            await self.send("PUT", path, {"level": priority})

    async def entry(self, name: str) -> Any:
        return await self.read(f"/entries/{self.entries[name]}")

    async def submit_reading(
        self, name: str, *actions: Json, version: int = 1, expect: int = 200, **parts: Any
    ) -> Any:
        body = {"text_version": version, "category_ids": [], "new_categories": []} | parts
        path = f"/entries/{self.entries[name]}/reading"
        saved = await self.send("PUT", path, body | {"actions": list(actions)}, expect)
        for action in saved.get("actions", []):
            self.actions.setdefault(action["details"]["title"], action["id"])
            self.keep_task(action)
        return saved

    async def answer(self, title: str, step: str, body: Json | None = None) -> Any:
        action = await self.send("POST", f"/actions/{self.actions[title]}/{step}", body)
        self.keep_task(action)
        return action

    def keep_task(self, action: Json) -> None:
        """Know the task of a confirmed action, as one that was added directly."""
        if action["details"]["kind"] == "task" and action["made_id"] is not None:
            self.tasks[action["details"]["title"]] = action["made_id"]

    def entry_names(self) -> dict[str, str]:
        return {entry_id: name for name, entry_id in self.entries.items()}

    async def names(self, query: str = "") -> list[str]:
        """The entries that a list shows, in its order."""
        known = self.entry_names()
        return [known[entry["id"]] for entry in await self.read(f"/entries{query}")]

    async def waiting(self) -> list[str]:
        return [action["details"]["title"] for action in await self.read("/actions")]

    async def end_day(self, day: str) -> None:
        """Each confirmed action has its one task or reminder, and no other action has any."""
        await super().end_day(day)
        actions = [await self.read(f"/actions/{action_id}") for action_id in self.actions.values()]
        wanted = [action["made_id"] for action in actions if action["status"] == "confirmed"]
        written = set(self.entries.values())
        made = [
            row["id"]
            for row in [*await self.read("/tasks"), *await self.read("/reminders")]
            if row["entry_id"] in written and row["status"] != "cancelled"
        ]
        assert sorted(made) == sorted(wanted)


async def before_the_week(me: JournalOwner) -> None:
    for name in ("Piano", "Home"):
        made = await me.send("POST", "/categories", {"name": name}, expect=201)
        me.categories[name] = made["id"]
    await me.add_commitment("Lecture", "Mon", "10:00", "12:00")
    await me.add_commitment("Choir", "Sun", "17:00", "18:30")
    await me.add_task("Essay", 120)


async def monday_an_entry_becomes_a_task(me: JournalOwner) -> None:
    await me.wait_until("Mon", "08:00")
    await me.plan("Mon", ("Essay", "13:00", "14:00"))
    await me.wait_until("Mon", "18:00")
    await me.check_in("Mon", "13:00", "need_more_time", 60)

    text = "Good lesson. I should practise the slow movement before Friday."
    await me.write("lesson", text, priority="high")
    photos = f"/entries/{me.entries['lesson']}/images"
    assert (await me.client.post(photos, content=PHOTO)).status_code == 201
    # Nothing is plugged in to read entries, so every reading is written by hand.
    await me.send("POST", f"/entries/{me.entries['lesson']}/read", expect=503)
    practise = found_action(
        "I should practise the slow movement before Friday.",
        "Practise slow movement",
        duration_minutes=45,
        deadline=at("Thu", "21:00").isoformat(),
        activity="piano practice",
    )
    piano = [me.categories["Piano"]]
    saved = await me.submit_reading(
        "lesson", practise, category_ids=piano, new_categories=["Lessons"]
    )
    [lessons] = saved["suggested_categories"]
    accepted = await me.send("POST", f"/category-suggestions/{lessons['id']}/accept")
    me.categories["Lessons"] = accepted["category_id"]

    # Accepting one made the categories the owner's own, so a new reading leaves them alone.
    again = await me.submit_reading("lesson", practise)
    assert [c["name"] for c in again["entry"]["categories"]] == ["Lessons", "Piano"]

    assert await me.waiting() == ["Practise slow movement"]
    assert set(await me.attention()) == {"Essay"}  # it is no task until the owner says so
    await me.answer("Practise slow movement", "confirm")
    assert (await me.attention())["Practise slow movement"] == ["no_time", "misses_deadline"]


async def tuesday_it_gets_a_time(me: JournalOwner) -> None:
    await me.wait_until("Tue", "08:00")
    await me.plan("Tue", ("Practise slow movement", "09:00", "09:45"), ("Essay", "11:00", "12:00"))
    assert await me.attention() == {}
    assert await me.names("?progress=open") == ["lesson"]
    await me.wait_until("Tue", "12:00")
    await me.check_in("Tue", "09:00", "done", 50)
    await me.finish("Practise slow movement", "Tue")
    assert await me.names("?progress=all_done") == ["lesson"]
    await me.check_in("Tue", "11:00", "done", 60)
    await me.finish("Essay", "Tue")

    # One action is added without asking. The other asks, and the owner changes its time.
    text = "The A string is fraying, so buy a new set. Ring the shop first."
    await me.write("strings", text, priority="low")
    buy = found_action("buy a new set", "Buy strings", add_now=True, duration_minutes=30)
    due = at("Wed", "09:00").isoformat()
    ring = found_action("Ring the shop first.", "Ring the shop", due_at=due)
    await me.submit_reading("strings", buy, ring, category_ids=[me.categories["Piano"]])
    assert await me.waiting() == ["Ring the shop"]
    later = ring["details"] | {"due_at": at("Wed", "10:30").isoformat()}
    await me.answer("Ring the shop", "confirm", {"details": later})


async def wednesday_an_entry_is_edited_after_a_reading(me: JournalOwner) -> None:
    await me.wait_until("Wed", "08:00")
    text = "Recital on Saturday. I should book a room. Maybe bake a cake."
    await me.write("recital", text, priority="normal")
    book = found_action("I should book a room.", "Book a room", duration_minutes=15)
    cake = found_action("Maybe bake a cake.", "Bake a cake", duration_minutes=90)
    await me.submit_reading("recital", book, cake)
    await me.answer("Book a room", "confirm")

    edited = "Recital on Sunday. I should book a room. I need to print programmes."
    await me.send("PATCH", f"/entries/{me.entries['recital']}", {"text": edited})
    # A reading of the old text comes in late. It is refused, and changes nothing.
    late = await me.submit_reading("recital", cake | {"add_now": True}, expect=409)
    assert late["detail"] == "the reading is of version 1 of the text, which is now at version 2"
    assert await me.waiting() == ["Bake a cake"]

    # The new one words the room differently, which doesn't add it again.
    reworded = found_action("I should book a room.", "Reserve the hall", duration_minutes=20)
    programmes = found_action(
        "I need to print programmes.", "Print programmes", duration_minutes=30
    )
    saved = await me.submit_reading("recital", reworded, programmes, version=2)
    assert saved["left_out"] == [0]
    assert await me.waiting() == ["Print programmes"]  # the cake went with the old text
    await me.answer("Print programmes", "confirm")

    await me.plan("Wed", ("Book a room", "09:00", "09:15"), ("Print programmes", "14:00", "14:30"))
    await me.wait_until("Wed", "15:00")
    await me.check_in("Wed", "09:00", "done", 10)
    await me.finish("Book a room", "Wed")
    await me.check_in("Wed", "14:00", "didnt_start", None)
    await me.plan("Thu", ("Buy strings", "11:00", "11:30"), ("Print programmes", "14:00", "14:30"))


async def thursday_an_action_is_undone(me: JournalOwner) -> None:
    await me.wait_until("Thu", "09:00")
    undone = await me.answer("Buy strings", "undo")
    assert (undone["status"], undone["made_id"]) == ("dismissed", None)
    del me.tasks["Buy strings"]  # the only one the owner meant to lose
    assert await day_view(me, "Thu") == ["14:00-14:30 Print programmes: no answer"]

    # Reading the entry again doesn't bring it back.
    buy = found_action("buy a new set", "Buy strings", add_now=True, duration_minutes=30)
    assert (await me.submit_reading("strings", buy))["left_out"] == []
    assert (await me.read(f"/actions/{me.actions['Buy strings']}"))["status"] == "dismissed"
    assert "Buy strings" not in {task["title"] for task in await me.read("/tasks")}

    await me.wait_until("Thu", "15:00")
    await me.check_in("Thu", "14:00", "done", 25)
    await me.finish("Print programmes", "Thu")


async def friday_an_action_is_dismissed(me: JournalOwner) -> None:
    await me.wait_until("Fri", "20:00")
    await me.write("tired", "Tired today. Maybe I should go for a run. Bed by ten.")
    run = found_action("Maybe I should go for a run.", "Go for a run", duration_minutes=30)
    due = at("Fri", "22:00").isoformat()
    bed = found_action("Bed by ten.", "Go to bed", add_now=True, due_at=due)
    await me.submit_reading("tired", run, bed)
    assert "tired" in await me.names("?progress=open")
    await me.answer("Go for a run", "dismiss")
    await me.answer("Go to bed", "undo")
    await me.submit_reading("tired", run | {"add_now": True}, bed)
    assert await me.waiting() == []
    assert await me.names("?progress=nothing_to_do") == ["tired"]


async def saturday_an_entry_is_deleted(me: JournalOwner) -> None:
    await me.wait_until("Sat", "10:00")
    await me.write("birthday", "Grandma turns 80. Call her. Cake at two. Send flowers.", "high")
    call = found_action("Call her.", "Call grandma", add_now=True, duration_minutes=45)
    flowers = found_action("Send flowers.", "Send flowers", duration_minutes=10)
    due = at("Sun", "14:00").isoformat()
    cake = found_action("Cake at two.", "Cake at Grandma's", add_now=True, due_at=due)
    home = me.categories["Home"]
    await me.submit_reading("birthday", call, cake, flowers, category_ids=[home])
    assert await me.names(f"?category_id={home}") == ["birthday"]
    await me.plan("Sun", ("Call grandma", "15:00", "15:45"))
    assert await me.names("?sort=priority") == ["birthday", "lesson", "recital", "strings", "tired"]

    await me.send("DELETE", f"/entries/{me.entries['birthday']}")
    # The task, its time and the reminder stay. What still waited can't be added any more.
    assert [block["title"] for block in (await me.day("Sun"))["blocks"]] == ["Call grandma"]
    assert await me.waiting() == []
    await me.send("POST", f"/actions/{me.actions['Send flowers']}/confirm", expect=409)
    await me.submit_reading("birthday", flowers, expect=409)


async def sunday_everything_asks_first(me: JournalOwner) -> None:
    await me.wait_until("Sun", "15:45")
    await me.check_in("Sun", "15:00", "done", 60)
    await me.finish("Call grandma", "Sun")
    await me.send("PATCH", "/settings/journal", {"always_ask": True})
    await me.wait_until("Sun", "20:00")
    await me.write("concert", "The recital went well. Thank the teacher.")
    thank = found_action(
        "Thank the teacher.", "Thank the teacher", add_now=True, duration_minutes=10
    )
    await me.submit_reading("concert", thank, category_ids=[me.categories["Piano"]])
    # The owner leaves it at that, so it still waits.


@pytest.fixture(scope="module")
async def lived(
    engine: AsyncEngine, tmp_path_factory: pytest.TempPathFactory
) -> AsyncIterator[JournalOwner]:
    """The assistant just after the week. The tests below only read what it left behind.

    A step that goes wrong on a day fails here, because the days after build on it.
    """
    me = JournalOwner(engine, tmp_path_factory.mktemp("images"))
    async with me.client:
        await me.sign_in()
        await before_the_week(me)
        await me.live(
            monday_an_entry_becomes_a_task,
            tuesday_it_gets_a_time,
            wednesday_an_entry_is_edited_after_a_reading,
            thursday_an_action_is_undone,
            friday_an_action_is_dismissed,
            saturday_an_entry_is_deleted,
            sunday_everything_asks_first,
        )
        yield me


async def test_entries_are_listed_by_date_and_by_priority(lived: JournalOwner) -> None:
    newest_first = ["concert", "tired", "recital", "strings", "lesson"]
    assert await lived.names() == newest_first
    # High, normal, low, and then those without one, newest first.
    by_priority = ["lesson", "recital", "strings", "concert", "tired"]
    assert await lived.names("?sort=priority") == by_priority
    some_days = f"?first_day={DATES['Tue']}&last_day={DATES['Fri']}"
    assert await lived.names(some_days) == ["tired", "recital", "strings"]
    assert await lived.names(f"{some_days}&sort=priority") == ["recital", "strings", "tired"]


async def test_entries_are_listed_by_category(lived: JournalOwner) -> None:
    filed = {
        name: await lived.names(f"?category_id={category_id}")
        for name, category_id in lived.categories.items()
    }
    # The strings were read again without a category. The lesson's are the owner's own by now.
    assert filed == {"Piano": ["concert", "lesson"], "Home": [], "Lessons": ["lesson"]}


async def test_entries_show_whether_their_actions_are_done(lived: JournalOwner) -> None:
    progress = {
        value: await lived.names(f"?progress={value}")
        for value in ("open", "all_done", "nothing_to_do")
    }
    assert progress == {
        # An action waits, and nobody has said that the shop was rung.
        "open": ["concert", "strings"],
        "all_done": ["recital", "lesson"],
        "nothing_to_do": ["tired"],
    }


async def test_each_action_ended_as_the_owner_answered(lived: JournalOwner) -> None:
    actions = {
        title: await lived.read(f"/actions/{action_id}")
        for title, action_id in lived.actions.items()
    }
    assert {t: (a["status"], a["added_without_asking"]) for t, a in actions.items()} == {
        "Practise slow movement": ("confirmed", False),
        "Buy strings": ("dismissed", True),  # undone
        "Ring the shop": ("confirmed", False),
        "Book a room": ("confirmed", False),
        "Bake a cake": ("replaced", False),
        "Print programmes": ("confirmed", False),
        "Go for a run": ("dismissed", False),
        "Go to bed": ("dismissed", True),  # undone
        "Call grandma": ("confirmed", True),
        "Cake at Grandma's": ("confirmed", True),
        "Send flowers": ("waiting", False),  # but its entry is deleted, so it isn't asked about
        "Thank the teacher": ("waiting", False),
    }
    assert await lived.waiting() == ["Thank the teacher"]


async def test_each_task_comes_from_its_entry_with_its_priority(lived: JournalOwner) -> None:
    known = lived.entry_names()
    tasks = await lived.read("/tasks")
    made = [(t["title"], known.get(t["entry_id"]), t["importance"], t["status"]) for t in tasks]
    assert made == [
        ("Essay", None, None, "completed"),  # added directly, so its entry is a quick one
        ("Practise slow movement", "lesson", "high", "completed"),
        ("Book a room", "recital", "normal", "completed"),
        ("Print programmes", "recital", "normal", "completed"),
        ("Call grandma", "birthday", "high", "completed"),
    ]
    assert (await lived.entry("birthday"))["deleted_at"] is not None
    assert await lived.attention() == {}


async def test_the_photo_stays_with_its_entry(lived: JournalOwner) -> None:
    [photo] = (await lived.entry("lesson"))["images"]
    viewed = await lived.client.get(f"/entries/{lived.entries['lesson']}/images/{photo['id']}")
    assert (viewed.headers["content-type"], viewed.content) == ("image/jpeg", PHOTO)


async def test_each_day_shows_what_came_from_the_journal(lived: JournalOwner) -> None:
    assert {day: await day_view(lived, day) for day in DAYS} == {
        "Mon": [
            "10:00-12:00 Lecture: fixed",
            "13:00-14:00 Essay: planned 60 min, took 60",
        ],
        "Tue": [
            "09:00-09:45 Practise slow movement: planned 45 min, took 50",
            "11:00-12:00 Essay: planned 60 min, took 60",
        ],
        "Wed": [
            "09:00-09:15 Book a room: planned 15 min, took 10",
            "10:30-10:30 Ring the shop: reminder",
            "14:00-14:30 Print programmes: didn't start",
        ],
        "Thu": ["14:00-14:30 Print programmes: planned 30 min, took 25"],
        "Fri": [],
        "Sat": [],
        "Sun": [
            "14:00-14:00 Cake at Grandma's: reminder",
            "15:00-15:45 Call grandma: planned 45 min, took 60",
            "17:00-18:30 Choir: fixed",
        ],
    }


async def test_the_undo_is_in_the_history_of_the_plan(lived: JournalOwner) -> None:
    assert await plan_history(lived, "Thu") == [
        ("submitted", ["+11:00 Buy strings", "+14:00 Print programmes"]),
        ("task_deleted", ["-11:00 Buy strings"]),
    ]


async def test_each_reminder_came_once_and_none_for_what_was_undone(lived: JournalOwner) -> None:
    assert [(e.title, e.occurred_at) for e in lived.fired] == [
        ("Essay", at("Mon", "13:00")),
        ("Practise slow movement", at("Tue", "09:00")),
        ("Essay", at("Tue", "11:00")),
        ("Book a room", at("Wed", "09:00")),
        ("Ring the shop", at("Wed", "10:30")),
        ("Print programmes", at("Wed", "14:00")),
        ("Print programmes", at("Thu", "14:00")),
        ("Cake at Grandma's", at("Sun", "14:00")),
        ("Call grandma", at("Sun", "15:00")),
    ]
