"""Changing the owner's settings."""

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from typing import TypedDict

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_planner.models import ChangeCounterRow, SettingsRow
from assistant_planner.repeating_store import move_deadlines
from assistant_planner.rules import Hours, Weekday
from assistant_planner.settings import PlannerSettings, current_settings, saved_hours


class RulesEdit(TypedDict, total=False):
    """What to change about the rules. A key that is left out stays as it is."""

    break_minutes: int
    min_block_minutes: int
    max_block_minutes: int


class SettingsRefusedError(Exception):
    """The settings don't make sense together. Nothing was saved."""


class SettingsStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get(self, user_id: str) -> PlannerSettings:
        async with self._sessions() as session:
            return await current_settings(session, user_id)

    async def change(
        self,
        user_id: str,
        *,
        timezone: str | None,
        hours: Mapping[Weekday, Hours | None],
        rules: RulesEdit,
        now: datetime,
    ) -> PlannerSettings:
        """Change what is given: a time zone unless None, and the weekdays in `hours`.

        No block, reminder or commitment moves. After a change of time zone, the
        deadlines that repeating tasks gave their tasks keep to the new clock, and
        calendars become due, because times in them without a zone follow the owner's.
        """
        async with self._sessions() as session:
            # Also takes the owner's lock, so no plan is being checked meanwhile.
            change = await next_change(session, ChangeCounterRow, user_id)
            before = await current_settings(session, user_id)
            after = replace(
                before,
                timezone=timezone or before.timezone,
                rules=replace(before.rules, hours={**before.rules.hours, **hours}, **rules),
            )
            shortest, longest = after.rules.min_block_minutes, after.rules.max_block_minutes
            if shortest > longest:
                raise SettingsRefusedError(
                    f"min_block_minutes ({shortest}) must not be more than "
                    f"max_block_minutes ({longest})"
                )
            if after == before:  # the change number isn't used up either
                return before
            await session.merge(
                SettingsRow(
                    user_id=user_id,
                    timezone=after.timezone,
                    planning_hours=saved_hours(after.rules.hours),
                    break_minutes=after.rules.break_minutes,
                    min_block_minutes=shortest,
                    max_block_minutes=longest,
                    change_number=change,
                )
            )
            if after.timezone != before.timezone:
                await move_deadlines(session, user_id, before.zone, after.zone, now, change)
            await session.commit()
            return replace(after, change_number=change)
