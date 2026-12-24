"""Sending in a reading of a journal entry, as whatever reads entries later will."""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_planner.store import PlannerStore
from assistant_reminders.store import ReminderStore
from gateway.app import create_app
from gateway.readings import EntryReader
from gateway.schemas import ReadingInputsOut
from gateway.settings import Settings

TEXT = "Lesson went well. I should practise the slow movement. The tuner opens at nine."
PRACTISE: dict[str, Any] = {
    "sentence": "I should practise the slow movement.",
    "details": {
        "kind": "task",
        "title": "Practise the slow movement",
        "duration_minutes": 45,
        "deadline": None,
        "importance": None,
        "activity": "piano practice",
    },
    "add_now": False,
}
RING: dict[str, Any] = {
    "sentence": "The tuner opens at nine.",
    "details": {
        "kind": "reminder",
        "title": "Ring the tuner",
        "notes": None,
        "due_at": "2027-01-11T09:00:00Z",
    },
    "add_now": False,
}
NOW = {"add_now": True}
EITHER = pytest.mark.parametrize("found", [PRACTISE, RING], ids=["task", "reminder"])


@pytest.fixture
async def entry_id(client: httpx.AsyncClient) -> str:
    written: str = (await client.post("/entries", json={"text": TEXT})).json()["id"]
    return written


def reading(*actions: dict[str, Any], **parts: Any) -> dict[str, Any]:
    empty = {"text_version": 1, "category_ids": [], "new_categories": []}
    return empty | {"actions": list(actions)} | parts


async def submit(client: httpx.AsyncClient, entry_id: str, body: object) -> httpx.Response:
    return await client.put(f"/entries/{entry_id}/reading", json=body)


async def read(client: httpx.AsyncClient, entry_id: str, body: object) -> dict[str, Any]:
    response = await submit(client, entry_id, body)
    assert response.status_code == 200, response.text
    saved: dict[str, Any] = response.json()
    return saved


async def add_category(client: httpx.AsyncClient, name: str) -> str:
    category_id: str = (await client.post("/categories", json={"name": name})).json()["id"]
    return category_id


async def fetch(client: httpx.AsyncClient, path: str) -> Any:
    response = await client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


async def everything(client: httpx.AsyncClient) -> list[Any]:
    paths = ("/entries", "/categories", "/category-suggestions", "/actions", "/tasks", "/reminders")
    return [await fetch(client, path) for path in paths]


async def made(client: httpx.AsyncClient) -> list[str]:
    """The titles of the tasks and open reminders there are."""
    reminders = [r for r in await fetch(client, "/reminders") if r["status"] == "scheduled"]
    return [row["title"] for row in [*await fetch(client, "/tasks"), *reminders]]


def titles(saved: dict[str, Any]) -> list[tuple[str, str]]:
    return [(a["details"]["title"], a["status"]) for a in saved["actions"]]


async def answer(client: httpx.AsyncClient, action: dict[str, Any], step: str) -> httpx.Response:
    return await client.post(f"/actions/{action['id']}/{step}")


async def answer_category(
    client: httpx.AsyncClient, suggestion: dict[str, Any], step: str
) -> httpx.Response:
    return await client.post(f"/category-suggestions/{suggestion['id']}/{step}")


async def crash(*_: Any, **__: Any) -> None:
    raise RuntimeError("crashed")


async def test_everything_needed_to_read_an_entry_is_read_in_one_step(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    piano = await add_category(client, "Piano")
    await client.post("/tasks", json={"title": "Scales", "activity": "piano practice"})
    await client.post("/tasks", json={"title": "Tidy desk"})
    await client.patch("/settings", json={"timezone": "Asia/Kolkata"})
    saved = await read(client, entry_id, reading(PRACTISE, new_categories=["Lessons"]))
    await answer(client, saved["actions"][0], "dismiss")

    inputs = await fetch(client, f"/entries/{entry_id}/reading/inputs")
    assert inputs == {
        "entry": await fetch(client, f"/entries/{entry_id}"),
        "actions": [await fetch(client, f"/actions/{saved['actions'][0]['id']}")],
        "suggested_categories": saved["suggested_categories"],
        "categories": [await fetch(client, f"/categories/{piano}")],
        "activities": ["piano practice"],
        "timezone": "Asia/Kolkata",
        "always_ask": False,
    }
    assert inputs["actions"][0]["status"] == "dismissed"


async def test_a_whole_reading_is_saved(client: httpx.AsyncClient, entry_id: str) -> None:
    piano = await add_category(client, "Piano")
    saved = await read(
        client,
        entry_id,
        reading(PRACTISE, RING, category_ids=[piano], new_categories=["Lessons"]),
    )
    assert saved["entry"] == await fetch(client, f"/entries/{entry_id}")
    assert [c["name"] for c in saved["entry"]["categories"]] == ["Piano"]
    assert [(a["sentence"], a["details"], a["status"]) for a in saved["actions"]] == [
        (PRACTISE["sentence"], PRACTISE["details"], "waiting"),
        (RING["sentence"], RING["details"], "waiting"),
    ]
    assert await fetch(client, "/actions") == saved["actions"]
    [suggestion] = saved["suggested_categories"]
    assert (suggestion["name"], suggestion["status"]) == ("Lessons", "waiting")
    assert await fetch(client, "/category-suggestions") == [suggestion]
    # Nothing is made or added to the owner's list until they say so.
    assert [c["name"] for c in await fetch(client, "/categories")] == ["Piano"]
    assert await made(client) == []


async def test_every_problem_is_listed_and_nothing_is_saved(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    piano, gone = await add_category(client, "Piano"), await add_category(client, "Gone")
    await client.delete(f"/categories/{gone}")
    before = await everything(client)
    bad = reading(
        PRACTISE | NOW,
        RING | {"sentence": "I never wrote this."},
        PRACTISE,
        category_ids=[piano, gone, str(uuid4())],
        new_categories=["Lessons", "PIANO", "lessons"],
    )
    refused = await submit(client, entry_id, bad)
    assert refused.status_code == 422
    assert [(p["loc"], p["msg"]) for p in refused.json()["detail"]] == [
        (["body", "category_ids", 1], "is not one of your categories"),
        (["body", "category_ids", 2], "is not one of your categories"),
        (
            ["body", "new_categories", 1],
            "you already have a category called Piano, so send its id in category_ids",
        ),
        (["body", "new_categories", 2], "is there twice"),
        (["body", "actions", 1, "sentence"], "is not in the entry's text"),
        (["body", "actions", 2], "is there twice"),
    ]
    assert await everything(client) == before


@pytest.mark.parametrize(
    "bad",
    [
        {"category_ids": [], "new_categories": [], "actions": []},
        {"text_version": 1},
        reading(text_version=0),
        reading(new_categories=[" "]),
        reading(new_categories=["x" * 51]),
        reading({"sentence": PRACTISE["sentence"], "details": PRACTISE["details"]}),
        reading(PRACTISE | {"details": {"kind": "reminder", "title": "No time"}}),
        reading(mood="good"),
    ],
)
async def test_malformed_readings_are_refused(
    client: httpx.AsyncClient, entry_id: str, bad: dict[str, Any]
) -> None:
    assert (await submit(client, entry_id, bad)).status_code == 422


async def test_a_reading_of_older_text_is_refused(client: httpx.AsyncClient, entry_id: str) -> None:
    await client.patch(f"/entries/{entry_id}", json={"text": TEXT + " Bought tea."})
    before = await everything(client)
    for version in (1, 3):
        stale = await submit(client, entry_id, reading(PRACTISE | NOW, text_version=version))
        assert stale.status_code == 409
        assert stale.json()["detail"] == (
            f"the reading is of version {version} of the text, which is now at version 2"
        )
    assert await everything(client) == before
    await read(client, entry_id, reading(PRACTISE, text_version=2))


async def test_only_your_entries_that_arent_deleted_can_be_read(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    await read(client, entry_id, reading(PRACTISE, new_categories=["Lessons"]))
    [suggestion] = await fetch(client, "/category-suggestions")
    await client.delete(f"/entries/{entry_id}")
    for missing, status in ((entry_id, 409), (str(uuid4()), 404)):
        inputs = await client.get(f"/entries/{missing}/reading/inputs")
        assert inputs.status_code == status
        assert (await submit(client, missing, reading())).status_code == status
    assert await fetch(client, "/category-suggestions") == []
    assert (await answer_category(client, suggestion, "accept")).status_code == 409


@EITHER
async def test_an_action_can_be_added_without_asking_and_undone(
    client: httpx.AsyncClient, entry_id: str, found: dict[str, Any]
) -> None:
    [action] = (await read(client, entry_id, reading(found | NOW)))["actions"]
    assert (action["status"], action["added_without_asking"]) == ("confirmed", True)
    assert await fetch(client, "/actions") == []
    assert await made(client) == [found["details"]["title"]]
    kind = "tasks" if found is PRACTISE else "reminders"
    [row] = await fetch(client, f"/{kind}")
    assert (row["id"], row["entry_id"]) == (action["made_id"], entry_id)

    undone = await answer(client, action, "undo")
    assert (undone.status_code, undone.json()["status"]) == (200, "dismissed")
    assert undone.json()["made_id"] is None
    assert await made(client) == []
    assert (await answer(client, action, "undo")).json() == undone.json()  # a retry
    assert (await answer(client, action, "confirm")).status_code == 409

    # It counts as dismissed, so reading the entry again doesn't bring it back.
    assert (await read(client, entry_id, reading(found | NOW)))["actions"] == [undone.json()]
    assert await made(client) == []


async def test_one_you_confirmed_can_be_undone_too_but_not_one_that_waits(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    [action] = (await read(client, entry_id, reading(PRACTISE)))["actions"]
    assert (await answer(client, action, "undo")).status_code == 409
    confirmed = (await answer(client, action, "confirm")).json()
    assert confirmed["added_without_asking"] is False
    await client.delete(f"/entries/{entry_id}")
    assert (await answer(client, action, "undo")).json()["status"] == "dismissed"
    assert await made(client) == []
    assert (await answer(client, {"id": str(uuid4())}, "undo")).status_code == 404


@pytest.mark.parametrize("step", ["complete", "cancel"])
@EITHER
async def test_what_was_made_can_be_undone_after_it_is_closed(
    client: httpx.AsyncClient, entry_id: str, found: dict[str, Any], step: str
) -> None:
    [action] = (await read(client, entry_id, reading(found | NOW)))["actions"]
    kind = "tasks" if found is PRACTISE else "reminders"
    await client.post(f"/{kind}/{action['made_id']}/{step}")
    undone = await answer(client, action, "undo")
    assert (undone.status_code, undone.json()["status"]) == (200, "dismissed")
    assert await made(client) == []


async def test_undoing_a_task_takes_its_blocks_out_of_the_day(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    [action] = (await read(client, entry_id, reading(PRACTISE | NOW)))["actions"]
    block = {
        "task_id": action["made_id"],
        "starts_at": "2027-01-09T10:00:00Z",
        "ends_at": "2027-01-09T10:45:00Z",
    }
    plan = {"day": "2027-01-09", "base_version": 0, "blocks": [block]}
    assert (await client.put("/day-plans/2027-01-09", json=plan)).status_code == 200
    await answer(client, action, "undo")
    assert (await fetch(client, "/day-plans/2027-01-09"))["blocks"] == []


@EITHER
async def test_an_undo_cut_short_is_finished_by_undoing_again(
    client: httpx.AsyncClient,
    entry_id: str,
    found: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    [action] = (await read(client, entry_id, reading(found | NOW)))["actions"]
    with monkeypatch.context() as patch:
        patch.setattr(PlannerStore, "delete_task", crash)
        patch.setattr(ReminderStore, "cancel", crash)
        with pytest.raises(RuntimeError, match="crashed"):
            await answer(client, action, "undo")
    await client.delete(f"/entries/{entry_id}")
    [unfinished] = await fetch(client, "/actions")
    assert (unfinished["id"], unfinished["status"]) == (action["id"], "undoing")
    for step in ("confirm", "dismiss"):
        assert (await answer(client, action, step)).status_code == 409
    assert (await answer(client, action, "undo")).json()["status"] == "dismissed"
    assert (await fetch(client, "/actions"), await made(client)) == ([], [])


async def test_a_setting_makes_every_action_ask_first(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    start = await fetch(client, "/settings/journal")
    assert start == {"always_ask": False, "change_number": None}
    changed = await client.patch("/settings/journal", json={"always_ask": True})
    assert changed.json() == await fetch(client, "/settings/journal")
    assert changed.json()["always_ask"] is True
    again = await client.patch("/settings/journal", json={"always_ask": True})
    assert again.json() == changed.json()

    saved = await read(client, entry_id, reading(PRACTISE | NOW, RING | NOW))
    assert [(a["status"], a["added_without_asking"]) for a in saved["actions"]] == [
        ("waiting", False),
        ("waiting", False),
    ]
    assert await made(client) == []

    # Once it is off, a new reading may add them.
    await client.patch("/settings/journal", json={"always_ask": False})
    again_read = await read(client, entry_id, reading(PRACTISE | NOW, RING))
    assert [a["id"] for a in again_read["actions"]] == [a["id"] for a in saved["actions"]]
    assert [a["added_without_asking"] for a in again_read["actions"]] == [True, False]
    assert await made(client) == ["Practise the slow movement"]


@pytest.mark.parametrize("bad", [{}, {"always_ask": None}, {"always_ask": True, "x": 1}])
async def test_bad_journal_settings_are_refused(
    client: httpx.AsyncClient, bad: dict[str, Any]
) -> None:
    assert (await client.patch("/settings/journal", json=bad)).status_code == 422


async def test_accepting_a_new_category_adds_it_and_files_the_entry(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    piano = await add_category(client, "Piano")
    saved = await read(
        client, entry_id, reading(category_ids=[piano], new_categories=["Lessons", "Mood"])
    )
    lessons, mood = saved["suggested_categories"]
    accepted = await answer_category(client, lessons, "accept")
    assert (accepted.status_code, accepted.json()["status"]) == (200, "accepted")
    assert (await answer_category(client, lessons, "accept")).json() == accepted.json()
    dismissed = await answer_category(client, mood, "dismiss")
    assert (dismissed.status_code, dismissed.json()["status"]) == (200, "dismissed")
    assert (await answer_category(client, mood, "dismiss")).json() == dismissed.json()

    listed = {c["name"]: c["id"] for c in await fetch(client, "/categories")}
    assert set(listed) == {"Lessons", "Piano"}
    assert accepted.json()["category_id"] == listed["Lessons"]
    entry = await fetch(client, f"/entries/{entry_id}")
    assert [c["name"] for c in entry["categories"]] == ["Lessons", "Piano"]
    assert await fetch(client, "/category-suggestions") == []

    assert (await answer_category(client, lessons, "dismiss")).status_code == 409
    assert (await answer_category(client, mood, "accept")).status_code == 409
    missing = {"id": str(uuid4())}
    assert (await answer_category(client, missing, "accept")).status_code == 404


async def test_accepting_a_name_you_have_by_now_uses_that_category(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    saved = await read(client, entry_id, reading(new_categories=["Lessons"]))
    own = await add_category(client, "lessons")
    accepted = await answer_category(client, saved["suggested_categories"][0], "accept")
    assert accepted.json()["category_id"] == own
    assert [c["id"] for c in await fetch(client, "/categories")] == [own]
    assert [c["id"] for c in (await fetch(client, f"/entries/{entry_id}"))["categories"]] == [own]


async def test_reading_again_replaces_only_unanswered_suggestions(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    text = "Dismissed. Confirmed. By hand. Waiting. New."
    await client.patch(f"/entries/{entry_id}", json={"text": text})

    def found(sentence: str, title: str | None = None) -> dict[str, Any]:
        details = {"kind": "task", "title": title or sentence}
        return {"sentence": sentence, "details": details, "add_now": False}

    by_hand = {"sentence": "By hand.", "details": {"kind": "task", "title": "By hand."}}
    await client.post(f"/entries/{entry_id}/actions", json=by_hand)
    first = await read(
        client,
        entry_id,
        reading(
            *(found(s) for s in ("Dismissed.", "Confirmed.", "Waiting.")),
            text_version=2,
            new_categories=["No", "Yes", "Maybe"],
        ),
    )
    ids = {a["sentence"]: a for a in first["actions"]}
    await answer(client, ids["Dismissed."], "dismiss")
    await answer(client, ids["Confirmed."], "confirm")
    names = {s["name"]: s for s in first["suggested_categories"]}
    await answer_category(client, names["No"], "dismiss")
    await answer_category(client, names["Yes"], "accept")

    # A reading words things its own way each time.
    second = await read(
        client,
        entry_id,
        reading(
            found("Dismissed.", "Other"),
            found("Confirmed.", "Other"),
            found("By hand.", "Other"),
            found("New."),
            text_version=2,
            new_categories=["no", "yes", "Perhaps"],
        ),
    )
    assert sorted(titles(second)) == [
        ("By hand.", "waiting"),
        ("Confirmed.", "confirmed"),
        ("Dismissed.", "dismissed"),
        ("New.", "waiting"),
    ]
    assert [(s["name"], s["status"]) for s in second["suggested_categories"]] == [
        ("No", "dismissed"),
        ("Yes", "accepted"),
        ("Perhaps", "waiting"),
    ]
    assert second["left_out"] == [0, 1, 2]
    assert await made(client) == ["Confirmed."]

    # An old view can't answer what was replaced.
    assert (await fetch(client, f"/actions/{ids['Waiting.']['id']}"))["status"] == "replaced"
    for step in ("confirm", "dismiss", "undo"):
        assert (await answer(client, ids["Waiting."], step)).status_code == 409
    for step in ("accept", "dismiss"):
        assert (await answer_category(client, names["Maybe"], step)).status_code == 409


async def test_a_dismissed_action_stays_dismissed_however_its_sentence_is_quoted(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    [action] = (await read(client, entry_id, reading(PRACTISE)))["actions"]
    await answer(client, action, "dismiss")
    await client.patch(
        f"/entries/{entry_id}", json={"text": "Today, i should  practise the slow movement!"}
    )
    for sentence in (
        "i should  practise the slow movement!",
        "i should  practise the slow movement",
    ):
        again = PRACTISE | NOW | {"sentence": sentence}
        saved = await read(client, entry_id, reading(again, text_version=2))
        assert [a["status"] for a in saved["actions"]] == ["dismissed"]
    assert await made(client) == []


@pytest.mark.parametrize(
    ("first", "then"),
    [
        ("Call the tuner and buy milk.", "Call the tuner"),
        ("Call the tuner", "Call the tuner and buy milk."),
        ("Call the tuner and", "tuner and buy milk"),
        ("“Call the tuner", "Call the tuner"),
    ],
)
async def test_an_undone_action_stays_undone_when_more_or_less_is_quoted(
    client: httpx.AsyncClient, first: str, then: str
) -> None:
    text = "“Call the tuner and buy milk.” Then rest."
    entry_id = (await client.post("/entries", json={"text": text})).json()["id"]
    body = reading(PRACTISE | NOW | {"sentence": first})
    [action] = (await read(client, entry_id, body))["actions"]
    await answer(client, action, "undo")
    rest = PRACTISE | {"sentence": "Then rest."}
    again = await read(client, entry_id, reading(PRACTISE | NOW | {"sentence": then}, rest))
    assert [a["status"] for a in again["actions"]] == ["dismissed", "waiting"]
    assert await made(client) == []


async def test_a_sentence_cut_in_the_middle_of_a_word_is_refused(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    refused = await submit(client, entry_id, reading(RING | {"sentence": "The tuner op"}))
    assert refused.json()["detail"][0]["msg"] == "is not in the entry's text"


async def test_answering_one_action_of_a_sentence_leaves_its_others_waiting(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    other = PRACTISE | {"details": {"kind": "task", "title": "Find the score"}}
    first, second = (await read(client, entry_id, reading(PRACTISE, other)))["actions"]
    dismissed = (await answer(client, first, "dismiss")).json()
    assert (await read(client, entry_id, reading(other)))["actions"] == [dismissed, second]
    # Unless the reading no longer finds anything there.
    assert (await read(client, entry_id, reading()))["actions"] == [dismissed]


async def test_sending_the_same_reading_again_changes_nothing(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    piano = await add_category(client, "Piano")
    body = reading(PRACTISE, RING | NOW, category_ids=[piano], new_categories=["Lessons"])
    first = await read(client, entry_id, body)
    before = await everything(client)
    assert await read(client, entry_id, body) == first
    assert await everything(client) == before

    # Nor does a late one, once its suggestions are answered.
    await answer(client, first["actions"][0], "confirm")
    await answer_category(client, first["suggested_categories"][0], "accept")
    before = await everything(client)
    await read(client, entry_id, body)
    assert await everything(client) == before


async def test_reading_again_replaces_the_categories_a_reading_gave(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    piano, health = await add_category(client, "Piano"), await add_category(client, "Health")
    first = await read(client, entry_id, reading(category_ids=[piano]))
    second = await read(client, entry_id, reading(category_ids=[health]))
    assert [c["name"] for c in second["entry"]["categories"]] == ["Health"]
    assert second["entry"]["change_number"] > first["entry"]["change_number"]
    assert second["entry"]["filed_by_owner"] is False


@pytest.mark.parametrize("own", [["Health"], ["Piano"], []], ids=["other", "same", "none"])
async def test_categories_you_set_are_left_alone(
    client: httpx.AsyncClient, entry_id: str, own: list[str]
) -> None:
    ids = {name: await add_category(client, name) for name in ("Piano", "Health")}
    await read(client, entry_id, reading(category_ids=[ids["Piano"]]))
    path = f"/entries/{entry_id}/categories"
    filed = (await client.put(path, json={"category_ids": [ids[name] for name in own]})).json()
    assert filed["filed_by_owner"] is True
    saved = await read(client, entry_id, reading(category_ids=list(ids.values())))
    assert saved["entry"] == filed


async def test_an_accepted_category_is_left_alone(client: httpx.AsyncClient, entry_id: str) -> None:
    saved = await read(client, entry_id, reading(new_categories=["Lessons"]))
    await answer_category(client, saved["suggested_categories"][0], "accept")
    again = await read(client, entry_id, reading())
    assert [c["name"] for c in again["entry"]["categories"]] == ["Lessons"]


@EITHER
async def test_a_reading_cut_short_is_finished_by_sending_it_again(
    client: httpx.AsyncClient,
    entry_id: str,
    found: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = reading(found | NOW, new_categories=["Lessons"])
    with monkeypatch.context() as patch:
        patch.setattr("assistant_journal.actions.ActionStore.finish", crash)
        with pytest.raises(RuntimeError, match="crashed"):
            await submit(client, entry_id, body)
    [unfinished] = await fetch(client, "/actions")
    assert unfinished["status"] == "confirming"
    # The category was added by hand meanwhile, which is no reason to refuse a repeat.
    await add_category(client, "Lessons")
    [action] = (await read(client, entry_id, body))["actions"]
    assert (action["id"], action["status"]) == (unfinished["id"], "confirmed")
    assert await made(client) == [found["details"]["title"]]


@EITHER
async def test_one_cut_short_while_it_was_added_can_be_undone(
    client: httpx.AsyncClient,
    entry_id: str,
    found: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(PlannerStore, "add_task", crash)
        patch.setattr(ReminderStore, "make", crash)
        with pytest.raises(RuntimeError, match="crashed"):
            await submit(client, entry_id, reading(found | NOW))
    [unfinished] = await fetch(client, "/actions")
    assert (await answer(client, unfinished, "undo")).json()["status"] == "dismissed"
    assert await made(client) == []


async def test_the_same_reading_sent_twice_at_once_makes_one_of_each(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    body = reading(PRACTISE | NOW, RING | NOW, new_categories=["Lessons"])
    answers = await asyncio.gather(*(submit(client, entry_id, body) for _ in range(5)))
    assert [a.status_code for a in answers] == [200] * 5
    assert sorted(await made(client)) == ["Practise the slow movement", "Ring the tuner"]
    assert len(await fetch(client, "/category-suggestions")) == 1


async def test_with_nothing_plugged_in_no_entry_can_be_read_for_you(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    before = await everything(client)
    response = await client.post(f"/entries/{entry_id}/read")
    assert response.status_code == 503
    assert response.json()["detail"] == "nothing is set up to read entries yet"
    assert await everything(client) == before


type Plug = Callable[[EntryReader], AbstractAsyncContextManager[httpx.AsyncClient]]


@pytest.fixture
def plug(client: httpx.AsyncClient, engine: AsyncEngine, settings: Settings, clock: Any) -> Plug:
    """A client of a gateway with this code in the slot."""

    @asynccontextmanager
    async def plugged(reader: EntryReader) -> AsyncIterator[httpx.AsyncClient]:
        app = create_app(settings, engine=engine, planner_clock=clock, entry_reader=reader)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test", headers=client.headers
        ) as other:
            yield other

    return plugged


async def test_plugged_in_code_reads_the_entry(
    client: httpx.AsyncClient, entry_id: str, plug: Plug
) -> None:
    async def stand_in(inputs: ReadingInputsOut) -> object:
        assert inputs.entry.text == TEXT
        return reading(PRACTISE | NOW, RING, text_version=inputs.entry.text_version)

    async with plug(stand_in) as plugged:
        response = await plugged.post(f"/entries/{entry_id}/read")
    assert response.status_code == 200, response.text
    assert titles(response.json()) == [
        ("Practise the slow movement", "confirmed"),
        ("Ring the tuner", "waiting"),
    ]
    assert await made(client) == ["Practise the slow movement"]


@pytest.mark.parametrize(
    ("returned", "status", "loc"),
    [
        (ConnectionError("no answer"), 502, None),
        ("a nice entry", 422, ["body"]),
        (reading(PRACTISE | {"add_now": "perhaps"}), 422, ["body", "actions", 0, "add_now"]),
        (
            reading(PRACTISE | {"sentence": "Not there."}),
            422,
            ["body", "actions", 0, "sentence"],
        ),
        (reading(PRACTISE, text_version=2), 409, None),
    ],
)
async def test_reading_code_that_fails_or_errs_changes_nothing(
    client: httpx.AsyncClient,
    entry_id: str,
    plug: Plug,
    returned: object,
    status: int,
    loc: list[str | int] | None,
) -> None:
    await read(client, entry_id, reading(RING, new_categories=["Lessons"]))
    before = await everything(client)
    async with plug(AsyncMock(side_effect=[returned])) as plugged:
        response = await plugged.post(f"/entries/{entry_id}/read")
    assert response.status_code == status
    if loc is not None:
        assert response.json()["detail"][0]["loc"] == loc
    assert await everything(client) == before


async def test_text_edited_while_it_is_read_gets_the_reading_refused(
    client: httpx.AsyncClient, entry_id: str, plug: Plug
) -> None:
    async def slow(inputs: ReadingInputsOut) -> object:
        await client.patch(f"/entries/{entry_id}", json={"text": "Never mind."})
        return reading(PRACTISE | NOW, text_version=inputs.entry.text_version)

    async with plug(slow) as plugged:
        assert (await plugged.post(f"/entries/{entry_id}/read")).status_code == 409
    assert await made(client) == []


async def test_suggestions_are_listed_oldest_first(client: httpx.AsyncClient, clock: Any) -> None:
    for number in range(3):
        entry = (await client.post("/entries", json={"text": "Some text."})).json()
        await read(client, entry["id"], reading(new_categories=[f"B{number}", f"A{number}"]))
        clock.now += timedelta(minutes=1)
    names = [s["name"] for s in await fetch(client, "/category-suggestions")]
    assert names == ["B0", "A0", "B1", "A1", "B2", "A2"]


async def test_replaced_and_undone_actions_leave_an_entry_nothing_to_do(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    async def progress() -> list[str]:
        kinds = ("open", "all_done", "nothing_to_do")
        return [kind for kind in kinds if await fetch(client, f"/entries?progress={kind}")]

    await read(client, entry_id, reading(PRACTISE))
    assert await progress() == ["open"]
    await read(client, entry_id, reading())
    assert await progress() == ["nothing_to_do"]
    [action] = (await read(client, entry_id, reading(RING | NOW)))["actions"]
    assert await progress() == ["open"]
    await answer(client, action, "undo")
    assert await progress() == ["nothing_to_do"]
