"""Tables in the `journal` schema. Only this package reads or writes them."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Index, MetaData, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from assistant_database.changes import ChangeCounter, Tracked


class Base(DeclarativeBase):
    metadata = MetaData(schema="journal")


class ChangeCounterRow(ChangeCounter, Base):
    pass


class EntryRow(Tracked, Base):
    __tablename__ = "entries"
    __table_args__ = (Index("ix_entries_user_change_number", "user_id", "change_number"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
