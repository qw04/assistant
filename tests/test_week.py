"""A whole week of planning, with every service running.

The owner plans each day by hand, so nothing here depends on a model.
"""

from collections.abc import AsyncIterator
from itertools import combinations

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.simulated_week import DATES, DAYS, Assistant, Json, at, day_view, plan_history


async def before_the_week(me: Assistant) -> None:
    await me.add_commitment("Lecture", "Mon", "10:00", "12:00", repeats="weekly")
    await me.add_commitment("Choir", "Sun before", "17:00", "18:30", repeats="weekly")
    scales = {"title": "Scales", "duration_minutes": 60, "activity": "piano practice"}
    repeats = {"repeats": "daily", "first_day": DATES["Mon"], "deadline_time": "20:30"}
    await me.send("POST", "/repeating-tasks", scales | repeats, expect=201)
    await me.add_task("Essay", 240, deadline=at("Fri", "17:00").isoformat(), importance="high")
    await me.add_task("Tidy desk", 30)
    await me.add_task("New piece", 120, activity="piano practice")
    await me.add_task("Call grandma", 45)
    await me.add_task("Fix bike", 60)
    await me.add_task("Book dentist", None)
    bins = {"title": "Bins out", "due_at": at("Tue", "19:00").isoformat()}
    await me.send("POST", "/reminders", bins, expect=201)

    assert (await me.attention())["Book dentist"] == ["no_duration"]
    # Nothing is plugged in to plan days, so every plan below is written by hand.
    await me.send("POST", f"/day-plans/{DATES['Mon']}/plan", expect=503)


async def monday_goes_to_plan(me: Assistant) -> None:
    await me.wait_until("Mon", "08:00")
    refused = await me.plan(
        "Mon", ("Scales", "09:00", "10:00"), ("Essay", "11:30", "13:00"), expect=422
    )
    [problem] = refused["detail"]
    assert problem["msg"].startswith('must not overlap "Lecture"')
    assert (await me.day("Mon"))["version"] == 0

    await me.plan(
        "Mon",
        ("Scales", "09:00", "10:00"),
        ("Essay", "13:00", "14:30"),
        ("Tidy desk", "15:00", "15:30"),
    )
    await me.wait_until("Mon", "15:30")
    await me.check_in("Mon", "09:00", "done", 55)
    await me.finish("Scales", "Mon")
    await me.check_in("Mon", "13:00", "need_more_time", 90)
    await me.check_in("Mon", "15:00", "done", 20)
    await me.finish("Tidy desk", "Mon")
    assert await me.out_of_date("Mon") == []


async def tuesday_overruns(me: Assistant) -> None:
    await me.wait_until("Tue", "08:00")
    morning = ("Scales", "09:00", "10:00"), ("Essay", "10:30", "12:00")
    piece, grandma = ("New piece", "12:15", "13:15"), ("Call grandma", "16:00", "16:45")
    await me.plan("Tue", *morning, piece, grandma)
    await me.wait_until("Tue", "10:00")
    await me.check_in("Tue", "09:00", "done", 60)
    await me.finish("Scales", "Tue")

    # The essay takes until 12:40, so the new piece can't start at 12:15.
    await me.wait_until("Tue", "12:45")
    await me.check_in("Tue", "10:30", "need_more_time", 130)
    await me.check_in("Tue", "12:15", "didnt_start", None)
    assert sorted(await me.out_of_date("Tue")) == [
        '"Essay" took 130 minutes and ran into "New piece"',
        '"New piece" didn\'t start',
    ]
    later = ("New piece", "14:00", "15:00")
    # A plan made before the check-ins were known is refused.
    await me.plan("Tue", *morning, piece, later, grandma, base_version=1, expect=409)
    known = (await me.day("Tue"))["version"]
    saved = await me.plan("Tue", *morning, piece, later, grandma, base_version=known)
    # The answer got lost, so the same request is sent again.
    assert await me.plan("Tue", *morning, piece, later, grandma, base_version=known) == saved
    assert await me.out_of_date("Tue") == []

    await me.wait_until("Tue", "17:00")
    await me.check_in("Tue", "14:00", "done", 60)
    await me.check_in("Tue", "16:00", "done", 50)
    await me.finish("Call grandma", "Tue")


async def wednesday_misses_a_block(me: Assistant) -> None:
    await me.wait_until("Wed", "08:00")
    scales, essay = ("Scales", "09:00", "10:00"), ("Essay", "11:00", "12:00")
    bike = ("Fix bike", "14:00", "15:00")
    await me.plan("Wed", scales, essay, bike)
    await me.wait_until("Wed", "10:15")
    assert "Scales" not in await me.attention()
    await me.check_in("Wed", "09:00", "didnt_start", None)
    assert await me.out_of_date("Wed") == ['"Scales" didn\'t start']
    assert (await me.attention())["Scales"] == ["no_time", "misses_deadline"]
    await me.plan("Wed", scales, essay, bike, ("Scales", "18:00", "19:00"))

    await me.wait_until("Wed", "13:00")
    await me.check_in("Wed", "11:00", "done", 60)
    await me.finish("Essay", "Wed")
    await me.send("POST", f"/tasks/{me.tasks['Fix bike']}/cancel")
    await me.wait_until("Wed", "19:15")
    await me.check_in("Wed", "18:00", "done", 65)
    await me.finish("Scales", "Wed")


async def thursday_gains_a_commitment(me: Assistant) -> None:
    await me.wait_until("Thu", "08:00")
    await me.send("PATCH", f"/tasks/{me.tasks['Book dentist']}", {"duration_minutes": 10})
    morning = ("Scales", "09:00", "10:00"), ("Book dentist", "10:15", "10:25")
    await me.plan("Thu", *morning, ("New piece", "14:00", "15:00"))
    await me.wait_until("Thu", "10:30")
    await me.check_in("Thu", "09:00", "done", 60)
    await me.check_in("Thu", "09:00", "done", 45)  # a correction
    await me.finish("Scales", "Thu")
    await me.check_in("Thu", "10:15", "done", 10)
    await me.finish("Book dentist", "Thu")

    await me.add_commitment("Dentist", "Thu", "14:30", "15:15")
    assert await me.out_of_date("Thu") == ['"New piece" overlaps "Dentist"']
    await me.plan("Thu", *morning, ("New piece", "15:30", "16:30"))
    assert await me.out_of_date("Thu") == []
    await me.wait_until("Thu", "17:00")
    await me.check_in("Thu", "15:30", "done", 50)
    await me.finish("New piece", "Thu")


async def friday_is_undone(me: Assistant) -> None:
    await me.wait_until("Fri", "08:00")
    await me.add_task("Buy strings", 30)
    await me.plan("Fri", ("Scales", "09:00", "10:00"), ("Buy strings", "11:00", "11:30"))
    await me.wait_until("Fri", "08:15")
    await me.plan("Fri", ("Scales", "16:00", "17:00"), ("Buy strings", "11:00", "11:30"))
    await me.wait_until("Fri", "08:30")
    undo = {"version": 1, "base_version": 2}
    await me.send("POST", f"/day-plans/{DATES['Fri']}/restore", undo)

    await me.wait_until("Fri", "11:30")
    await me.check_in("Fri", "09:00", "didnt_start", None)
    await me.check_in("Fri", "11:00", "done", 25)
    await me.finish("Buy strings", "Fri")
    # The owner leaves it at that: Friday's scales are never done.


async def saturday_is_pinned_and_unanswered(me: Assistant) -> None:
    await me.wait_until("Sat", "08:00")
    saved = await me.plan("Sat", ("Scales", "10:00", "11:00"))
    await me.send("POST", f"/blocks/{saved['blocks'][0]['id']}/pin")
    refused = await me.plan("Sat", ("Scales", "12:00", "13:00"), expect=422)
    assert "the block pinned at 2027-03-27T10:00:00+00:00 must stay" in refused["detail"][0]["msg"]

    # Tomorrow is planned today, on tomorrow's clock.
    await me.wait_until("Sat", "14:00")
    await me.add_task("Record piece", 90)
    refused = await me.plan(
        "Sun", ("Scales", "08:30", "09:30"), ("Record piece", "16:00", "17:15"), expect=422
    )
    assert [problem["msg"] for problem in refused["detail"]] == [
        "must be inside planning hours, 2027-03-28T09:00:00+01:00 to 2027-03-28T21:00:00+01:00",
        'must not overlap "Choir", 2027-03-28T17:00:00+01:00 to 2027-03-28T18:30:00+01:00',
    ]
    await me.plan("Sun", ("Scales", "09:00", "10:00"), ("Record piece", "15:15", "16:45"))


async def sunday_changes_the_clocks(me: Assistant) -> None:
    await me.wait_until("Sun", "08:45")
    assert me.fired[-1].due_at == at("Sat", "10:00")  # nothing came an hour early
    await me.wait_until("Sun", "17:00")
    await me.check_in("Sun", "09:00", "done", 60)
    await me.finish("Scales", "Sun")
    await me.check_in("Sun", "15:15", "done", 100)
    await me.finish("Record piece", "Sun")
    assert await me.out_of_date("Sun") == []


@pytest.fixture(scope="module")
async def lived(
    engine: AsyncEngine, tmp_path_factory: pytest.TempPathFactory
) -> AsyncIterator[Assistant]:
    """The assistant just after the week. The tests below only read what it left behind.

    A step that goes wrong on a day fails here, because the days after build on it.
    """
    me = Assistant(engine, tmp_path_factory.mktemp("images"))
    async with me.client:
        await me.sign_in()
        await before_the_week(me)
        await me.live(
            monday_goes_to_plan,
            tuesday_overruns,
            wednesday_misses_a_block,
            thursday_gains_a_commitment,
            friday_is_undone,
            saturday_is_pinned_and_unanswered,
            sunday_changes_the_clocks,
        )
        yield me


async def test_each_day_shows_what_was_planned_against_what_was_real(lived: Assistant) -> None:
    assert {day: await day_view(lived, day) for day in DAYS} == {
        "Mon": [
            "09:00-10:00 Scales: planned 60 min, took 55",
            "10:00-12:00 Lecture: fixed",
            "13:00-14:30 Essay: planned 90 min, took 90",
            "15:00-15:30 Tidy desk: planned 30 min, took 20",
        ],
        "Tue": [
            "09:00-10:00 Scales: planned 60 min, took 60",
            "10:30-12:00 Essay: planned 90 min, took 130",
            "12:15-13:15 New piece: didn't start",
            "14:00-15:00 New piece: planned 60 min, took 60",
            "16:00-16:45 Call grandma: planned 45 min, took 50",
            "19:00-19:00 Bins out: reminder",
        ],
        "Wed": [
            "09:00-10:00 Scales: didn't start",
            "11:00-12:00 Essay: planned 60 min, took 60",
            "18:00-19:00 Scales: planned 60 min, took 65",
        ],
        "Thu": [
            "09:00-10:00 Scales: planned 60 min, took 45",
            "10:15-10:25 Book dentist: planned 10 min, took 10",
            "14:30-15:15 Dentist: fixed",
            "15:30-16:30 New piece: planned 60 min, took 50",
        ],
        "Fri": [
            "09:00-10:00 Scales: didn't start",
            "11:00-11:30 Buy strings: planned 30 min, took 25",
        ],
        "Sat": ["10:00-11:00 Scales: no answer"],
        "Sun": [
            "09:00-10:00 Scales: planned 60 min, took 60",
            "15:15-16:45 Record piece: planned 90 min, took 100",
            "17:00-18:30 Choir: fixed",
        ],
    }


def overlaps(one: Json, other: Json) -> bool:
    return bool(one["starts_at"] < other["ends_at"] and other["starts_at"] < one["ends_at"])


async def test_no_blocks_ever_overlapped_and_none_ended_up_over_a_commitment(
    lived: Assistant,
) -> None:
    for day in DAYS:
        for version in await lived.read(f"/day-plans/{DATES[day]}/versions"):
            for one, other in combinations(version["blocks"], 2):
                assert not overlaps(one, other), (day, version["version"])
        plan = await lived.day(day)
        for block in plan["blocks"]:
            assert not any(overlaps(block, fixed) for fixed in plan["commitments"]), day


async def test_no_task_was_lost(lived: Assistant) -> None:
    tasks = await lived.read("/tasks")
    assert [(t["title"], t["status"]) for t in tasks if t["occurs_on"] is None] == [
        ("Essay", "completed"),
        ("Tidy desk", "completed"),
        ("New piece", "completed"),
        ("Call grandma", "completed"),
        ("Fix bike", "cancelled"),
        ("Book dentist", "completed"),
        ("Buy strings", "completed"),
        ("Record piece", "completed"),
    ]
    scales = [(t["occurs_on"], t["status"]) for t in tasks if t["occurs_on"] is not None]
    assert scales[:8] == [
        (DATES["Mon"], "completed"),
        (DATES["Tue"], "completed"),
        (DATES["Wed"], "completed"),
        (DATES["Thu"], "completed"),
        (DATES["Fri"], "lapsed"),  # missed, and it didn't pile up
        (DATES["Sat"], "open"),  # no answer, so nothing is assumed
        (DATES["Sun"], "completed"),
        (DATES["Mon after"], "open"),
    ]
    coming = [
        (f"2027-{day}", "open") for day in ("03-30", "03-31", "04-01", "04-02", "04-03", "04-04")
    ]
    assert scales[8:] == coming
    assert await lived.attention() == {"Scales": ["no_time", "misses_deadline"]}  # today's


async def test_each_reminder_came_once_and_on_time(lived: Assistant) -> None:
    assert [(e.title, e.due_at) for e in lived.fired] == [
        ("Scales", at("Mon", "09:00")),
        ("Essay", at("Mon", "13:00")),
        ("Tidy desk", at("Mon", "15:00")),
        ("Scales", at("Tue", "09:00")),
        ("Essay", at("Tue", "10:30")),
        ("New piece", at("Tue", "12:15")),
        ("New piece", at("Tue", "14:00")),
        ("Call grandma", at("Tue", "16:00")),
        ("Bins out", at("Tue", "19:00")),
        ("Scales", at("Wed", "09:00")),
        ("Essay", at("Wed", "11:00")),
        ("Scales", at("Wed", "18:00")),
        ("Scales", at("Thu", "09:00")),
        ("Book dentist", at("Thu", "10:15")),
        ("New piece", at("Thu", "15:30")),
        ("Scales", at("Fri", "09:00")),
        ("Buy strings", at("Fri", "11:00")),
        ("Scales", at("Sat", "10:00")),
        ("Scales", at("Sun", "09:00")),
        ("Record piece", at("Sun", "15:15")),
    ]
    assert all(event.occurred_at == event.due_at for event in lived.fired)
    assert len({event.event_id for event in lived.fired}) == len(lived.fired)


async def test_the_history_explains_every_change_to_a_plan(lived: Assistant) -> None:
    assert {day: await plan_history(lived, day) for day in DAYS} == {
        "Mon": [("submitted", ["+09:00 Scales", "+13:00 Essay", "+15:00 Tidy desk"])],
        "Tue": [
            (
                "submitted",
                ["+09:00 Scales", "+10:30 Essay", "+12:15 New piece", "+16:00 Call grandma"],
            ),
            ("checked_in", []),  # the essay ran over
            ("checked_in", []),  # the new piece didn't start
            ("submitted", ["+14:00 New piece"]),
        ],
        "Wed": [
            ("submitted", ["+09:00 Scales", "+11:00 Essay", "+14:00 Fix bike"]),
            ("checked_in", []),  # the scales didn't start
            ("submitted", ["+18:00 Scales"]),
            ("task_cancelled", ["-14:00 Fix bike"]),
        ],
        "Thu": [
            ("submitted", ["+09:00 Scales", "+10:15 Book dentist", "+14:00 New piece"]),
            ("submitted", ["-14:00 New piece", "+15:30 New piece"]),
        ],
        "Fri": [
            ("submitted", ["+09:00 Scales", "+11:00 Buy strings"]),
            ("submitted", ["-09:00 Scales", "+16:00 Scales"]),
            ("restored", ["-16:00 Scales", "+09:00 Scales"]),
            ("checked_in", []),  # the scales didn't start
        ],
        "Sat": [("submitted", ["+10:00 Scales"])],
        "Sun": [("submitted", ["+09:00 Scales", "+15:15 Record piece"])],
    }


async def test_the_history_keeps_a_corrected_answer(lived: Assistant) -> None:
    [scales, *_] = (await lived.day("Thu"))["blocks"]
    answers = await lived.read(f"/blocks/{scales['id']}/check-ins")
    assert [(a["outcome"], a["actual_minutes"]) for a in answers] == [("done", 60), ("done", 45)]


async def test_the_history_explains_every_reminder(lived: Assistant) -> None:
    """Each block that was ever planned has one reminder, which fired or left with its block."""
    versions = [v for day in DAYS for v in await lived.read(f"/day-plans/{DATES[day]}/versions")]
    planned = {block["id"] for version in versions for block in version["blocks"]}
    reminders = await lived.read("/reminders")
    assert sorted(r["block_id"] for r in reminders if r["block_id"]) == sorted(planned)

    kept = {block["id"] for day in DAYS for block in (await lived.day(day))["blocks"]}
    for reminder in reminders:
        history = await lived.read(f"/reminders/{reminder['id']}/history")
        stayed = reminder["block_id"] is None or reminder["block_id"] in kept
        ending = "fired" if stayed else "cancelled"
        assert [record["action"] for record in history] == ["created", ending], reminder


async def test_real_times_add_up_per_activity(lived: Assistant) -> None:
    times = await lived.read("/real-times?activity=piano%20practice")
    assert [(t["title"], t["actual_minutes"]) for t in times] == [
        ("Scales", 55),
        ("Scales", 60),
        ("New piece", 60),
        ("Scales", 65),
        ("Scales", 45),
        ("New piece", 50),
        ("Scales", 60),
    ]


async def test_what_repeats_keeps_to_the_new_clock(lived: Assistant) -> None:
    [lecture] = (await lived.day("Mon after"))["commitments"]
    assert (lecture["starts_at"], lecture["ends_at"]) == (
        "2027-03-29T09:00:00Z",
        "2027-03-29T11:00:00Z",
    )
    deadlines = {t["occurs_on"]: t["deadline"] for t in await lived.read("/tasks")}
    assert deadlines[DATES["Sat"]] == "2027-03-27T20:30:00Z"
    assert deadlines[DATES["Sun"]] == "2027-03-28T19:30:00Z"
