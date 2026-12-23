"""What the owner has set for the journal."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_journal.models import ChangeCounterRow, SettingsRow


@dataclass(frozen=True)
class JournalSettings:
    """`always_ask` makes every action wait for the owner, whatever a reading says."""

    always_ask: bool = False
    change_number: int | None = None


class JournalSettingsStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get(self, user_id: str) -> JournalSettings:
        async with self._sessions() as session:
            return await current_settings(session, user_id)

    async def change(self, user_id: str, *, always_ask: bool) -> JournalSettings:
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            before = await current_settings(session, user_id)
            if before.always_ask == always_ask:
                return before
            await session.merge(
                SettingsRow(user_id=user_id, always_ask=always_ask, change_number=change)
            )
            return JournalSettings(always_ask, change)


async def current_settings(session: AsyncSession, user_id: str) -> JournalSettings:
    row = await session.get(SettingsRow, user_id)
    if row is None:
        return JournalSettings()
    return JournalSettings(always_ask=row.always_ask, change_number=row.change_number)
