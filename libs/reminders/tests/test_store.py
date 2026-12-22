import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from assistant_events import ReminderDue
from assistant_reminders.lifecycle import InvalidTransitionError, ReminderStatus
from assistant_reminders.store import (
    IdempotencyConflictError,
    NewReminder,
    ReminderNotFoundError,
    ReminderStore,
    SnoozeInPastError,
)

NOW = datetime(2027, 1, 9, 9, 0, tzinfo=UTC)
ME = "me"


def new(
    title: str = "Practise left-hand arpeggios", due_in: timedelta = timedelta(hours=1)
) -> NewReminder:
    return NewReminder(title=title, notes=None, due_at=NOW + due_in, timezone="Europe/London")


async def status_of(store: ReminderStore, reminder_id: UUID) -> ReminderStatus:
    reminder = await store.get(ME, reminder_id)
    assert reminder is not None
    return reminder.status


async def test_create_then_get(store: ReminderStore) -> None:
    created, is_new = await store.create(ME, new(), idempotency_key=None)
    assert is_new
    assert created.status is ReminderStatus.SCHEDULED
    assert await store.get(ME, created.id) == created


async def test_reminders_are_private_to_their_user(store: ReminderStore) -> None:
    created, _ = await store.create(ME, new(), idempotency_key=None)
    assert await store.get("someone-else", created.id) is None
    assert await store.list("someone-else") == []


async def test_same_idempotency_key_returns_the_first_reminder(store: ReminderStore) -> None:
    first, first_new = await store.create(ME, new(), idempotency_key="k1")
    again, again_new = await store.create(ME, new(), idempotency_key="k1")
    assert first_new
    assert not again_new
    assert again == first
    assert len(await store.list(ME)) == 1


async def test_reused_idempotency_key_with_different_body_is_rejected(store: ReminderStore) -> None:
    await store.create(ME, new("one"), idempotency_key="k1")
    with pytest.raises(IdempotencyConflictError):
        await store.create(ME, new("two"), idempotency_key="k1")


async def test_list_filters_by_status_and_orders_by_due_time(store: ReminderStore) -> None:
    later, _ = await store.create(ME, new("later", timedelta(hours=2)), idempotency_key=None)
    sooner, _ = await store.create(ME, new("sooner", timedelta(hours=1)), idempotency_key=None)
    await store.complete(ME, later.id, now=NOW)
    assert [r.title for r in await store.list(ME)] == ["sooner", "later"]
    assert [r.title for r in await store.list(ME, ReminderStatus.SCHEDULED)] == ["sooner"]
    assert sooner.id != later.id


async def test_complete_cancel_and_snooze_follow_the_lifecycle(store: ReminderStore) -> None:
    r, _ = await store.create(ME, new(), idempotency_key=None)
    snoozed = await store.snooze(ME, r.id, until=NOW + timedelta(days=1), now=NOW)
    assert snoozed.status is ReminderStatus.SCHEDULED
    assert snoozed.due_at == NOW + timedelta(days=1)
    assert snoozed.schedule_version == r.schedule_version + 1
    again = await store.snooze(ME, r.id, until=NOW + timedelta(days=1), now=NOW)
    assert again == snoozed  # a retried snooze changes nothing
    done = await store.complete(ME, r.id, now=NOW)
    assert done.status is ReminderStatus.COMPLETED
    assert await store.complete(ME, r.id, now=NOW) == done  # a retried complete changes nothing
    with pytest.raises(InvalidTransitionError):
        await store.cancel(ME, r.id, now=NOW)


async def test_snooze_must_be_after_now(store: ReminderStore) -> None:
    r, _ = await store.create(ME, new(), idempotency_key=None)
    with pytest.raises(SnoozeInPastError):
        await store.snooze(ME, r.id, until=NOW, now=NOW)


async def test_missing_reminder_raises_not_found(store: ReminderStore) -> None:
    r, _ = await store.create(ME, new(), idempotency_key=None)
    with pytest.raises(ReminderNotFoundError):
        await store.complete("someone-else", r.id, now=NOW)


class Recorder:
    def __init__(self) -> None:
        self.events: list[ReminderDue] = []

    async def __call__(self, event: ReminderDue) -> None:
        await asyncio.sleep(0.05)  # widen the window in which another scheduler could race
        self.events.append(event)


async def test_fire_due_fires_only_due_reminders(store: ReminderStore) -> None:
    due, _ = await store.create(ME, new("due", timedelta(minutes=-1)), idempotency_key=None)
    await store.create(ME, new("future", timedelta(minutes=5)), idempotency_key=None)
    rec = Recorder()
    fired = await store.fire_due(now=NOW, limit=10, publish=rec, trace_id="t1")
    assert fired == 1
    [event] = rec.events
    assert event.reminder_id == due.id
    assert event.event_id == ReminderDue.id_for(due.id, due.schedule_version)
    assert await status_of(store, due.id) is ReminderStatus.FIRED


async def test_two_schedulers_fire_each_due_reminder_once(store: ReminderStore) -> None:
    for i in range(20):
        await store.create(ME, new(f"r{i}", timedelta(minutes=-1)), idempotency_key=None)
    a, b = Recorder(), Recorder()
    await asyncio.gather(
        store.fire_due(now=NOW, limit=5, publish=a, trace_id="a"),
        store.fire_due(now=NOW, limit=5, publish=b, trace_id="b"),
        store.fire_due(now=NOW, limit=50, publish=a, trace_id="a2"),
        store.fire_due(now=NOW, limit=50, publish=b, trace_id="b2"),
    )
    ids = [e.reminder_id for e in a.events + b.events]
    assert len(ids) == 20
    assert len(set(ids)) == 20


async def test_a_failed_publish_leaves_the_reminder_scheduled(store: ReminderStore) -> None:
    r, _ = await store.create(ME, new("due", timedelta(minutes=-1)), idempotency_key=None)

    async def broken(event: ReminderDue) -> None:
        raise RuntimeError("queue down")

    with pytest.raises(RuntimeError):
        await store.fire_due(now=NOW, limit=10, publish=broken, trace_id="t")
    assert await status_of(store, r.id) is ReminderStatus.SCHEDULED


async def test_snoozing_a_fired_reminder_lets_it_fire_again_with_a_new_event_id(
    store: ReminderStore,
) -> None:
    r, _ = await store.create(ME, new("due", timedelta(minutes=-1)), idempotency_key=None)
    rec = Recorder()
    await store.fire_due(now=NOW, limit=10, publish=rec, trace_id="t")
    await store.snooze(ME, r.id, until=NOW + timedelta(minutes=10), now=NOW)
    await store.fire_due(now=NOW + timedelta(minutes=11), limit=10, publish=rec, trace_id="t")
    assert [e.reminder_id for e in rec.events] == [r.id, r.id]
    assert rec.events[0].event_id != rec.events[1].event_id
    refired = await store.get(ME, r.id)
    assert refired is not None
    assert refired.fired_at == NOW + timedelta(minutes=11)


async def test_snoozing_clears_the_previous_fire_time(store: ReminderStore) -> None:
    r, _ = await store.create(ME, new("due", timedelta(minutes=-1)), idempotency_key=None)
    await store.fire_due(now=NOW, limit=10, publish=Recorder(), trace_id="t")
    snoozed = await store.snooze(ME, r.id, until=NOW + timedelta(minutes=10), now=NOW)
    assert snoozed.fired_at is None


async def actions_in_history(store: ReminderStore, reminder_id: UUID) -> list[str]:
    return [record.action for record in await store.history(ME, reminder_id)]


async def test_the_same_request_arriving_twice_at_once_is_recorded_once(
    store: ReminderStore,
) -> None:
    r, _ = await store.create(ME, new(), idempotency_key=None)
    await asyncio.gather(*(store.complete(ME, r.id, now=NOW) for _ in range(5)))
    assert await actions_in_history(store, r.id) == ["created", "completed"]


async def test_a_failed_publish_records_no_fire(store: ReminderStore) -> None:
    r, _ = await store.create(ME, new("due", timedelta(minutes=-1)), idempotency_key=None)

    async def broken(event: ReminderDue) -> None:
        raise RuntimeError("queue down")

    with pytest.raises(RuntimeError):
        await store.fire_due(now=NOW, limit=10, publish=broken, trace_id="t")
    assert await actions_in_history(store, r.id) == ["created"]


async def test_history_is_private_to_its_user(store: ReminderStore) -> None:
    r, _ = await store.create(ME, new(), idempotency_key=None)
    with pytest.raises(ReminderNotFoundError):
        await store.history("someone-else", r.id)
