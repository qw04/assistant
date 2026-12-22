"""Change numbers and deleted markers, so a phone can later ask "what changed since N?".

Each library counts its owners' changes in its own schema (ADR 0002). One
operation takes one number and puts it on every row it writes. Taking a number
also locks the owner's counter until the transaction ends, so an owner's
changes in one library happen one at a time and appear in number order.
Numbers only go up, but some may be skipped.
"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, String
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column


class ChangeCounter:
    """Mixin for a library's `change_counters` table: the last number each owner used."""

    __tablename__ = "change_counters"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_change: Mapped[int] = mapped_column(BigInteger)


class Tracked:
    """Mixin for records a phone will copy. Deleted ones are marked, never removed."""

    change_number: Mapped[int] = mapped_column(BigInteger)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


async def next_change(session: AsyncSession, counter: type[ChangeCounter], user_id: str) -> int:
    """Take the owner's next change number and hold their lock until the transaction ends."""
    first = insert(counter).values(user_id=user_id, last_change=1)
    stmt = first.on_conflict_do_update(
        index_elements=["user_id"], set_={"last_change": counter.last_change + 1}
    ).returning(counter.last_change)
    return (await session.execute(stmt)).scalar_one()
