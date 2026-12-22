from uuid import UUID

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_reminders.db import make_sessions
from assistant_reminders.migrate import alembic_config, upgrade
from assistant_reminders.models import SCHEMA, Base
from assistant_reminders.store import ReminderStore


def _diff(connection: Connection) -> list[object]:
    ctx = MigrationContext.configure(
        connection,
        opts={
            "include_schemas": True,
            "include_name": lambda name, type_, _p: type_ != "schema" or name == SCHEMA,
            "version_table_schema": SCHEMA,
        },
    )
    return list(compare_metadata(ctx, Base.metadata))


async def test_migrations_match_the_models(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        assert await conn.run_sync(_diff) == []


def _migrate_to_0001(connection: Connection) -> None:
    cfg = alembic_config()
    cfg.attributes["connection"] = connection
    command.upgrade(cfg, "0001")


async def test_reminders_from_before_history_keep_what_is_known(engine: AsyncEngine) -> None:
    completed, refired, waiting = UUID(int=1), UUID(int=2), UUID(int=3)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA reminders CASCADE"))
        await conn.run_sync(_migrate_to_0001)
        await conn.execute(
            text("""
                INSERT INTO reminders.reminders
                    (id, user_id, title, due_at, timezone, status, schedule_version, fired_at,
                     created_at, updated_at)
                VALUES
                    (:completed, 'me', 'fired, then completed', '2027-01-09T09:00Z', 'UTC',
                     'completed', 0, '2027-01-09T09:01Z', '2027-01-08T09:00Z', '2027-01-09T09:30Z'),
                    (:refired, 'me', 'snoozed, then fired', '2027-01-10T09:00Z', 'UTC',
                     'fired', 1, '2027-01-10T09:01Z', '2027-01-08T09:00Z', '2027-01-10T09:01Z'),
                    (:waiting, 'me', 'snoozed, not due yet', '2027-01-11T09:00Z', 'UTC',
                     'scheduled', 1, NULL, '2027-01-08T09:00Z', '2027-01-10T08:00Z')
            """),
            {"completed": completed, "refired": refired, "waiting": waiting},
        )
    await upgrade(engine)

    store = ReminderStore(make_sessions(engine))
    assert [
        (r.action.value, r.occurred_at.isoformat()) for r in await store.history("me", completed)
    ] == [
        ("created", "2027-01-08T09:00:00+00:00"),
        ("fired", "2027-01-09T09:01:00+00:00"),
        ("completed", "2027-01-09T09:30:00+00:00"),
    ]
    assert [r.action.value for r in await store.history("me", refired)] == ["fired"]
    [snooze] = await store.history("me", waiting)
    assert (snooze.action.value, snooze.occurred_at.isoformat(), snooze.due_at.isoformat()) == (
        "snoozed",
        "2027-01-10T08:00:00+00:00",
        "2027-01-11T09:00:00+00:00",
    )
