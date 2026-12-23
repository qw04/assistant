"""Tables in the `journal` schema. Only this package reads or writes them."""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from assistant_database.changes import ChangeCounter, Tracked
from assistant_database.columns import text_enum
from assistant_journal.lifecycle import ActionStatus, SuggestionStatus


class Base(DeclarativeBase):
    metadata = MetaData(schema="journal")


class EntryKind(StrEnum):
    WRITTEN = "written"
    QUICK = "quick"
    """The one line made for a task, or a repeating one, that was added directly."""


class ImageFormat(StrEnum):
    JPEG = "jpeg"
    PNG = "png"
    WEBP = "webp"
    HEIC = "heic"

    @property
    def media_type(self) -> str:
        return f"image/{self.value}"


class ActionKind(StrEnum):
    TASK = "task"
    REMINDER = "reminder"


class Importance(StrEnum):
    """What a suggested task's importance would be. The planner has its own (ADR 0002)."""

    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


class ChangeCounterRow(ChangeCounter, Base):
    pass


class EntryRow(Tracked, Base):
    __tablename__ = "entries"
    __table_args__ = (
        Index("ix_entries_user_change_number", "user_id", "change_number"),
        Index("ix_entries_user_created_at", "user_id", "created_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64))
    kind: Mapped[EntryKind] = mapped_column(text_enum(EntryKind, "entry_kind"))
    text: Mapped[str] = mapped_column(Text)
    text_version: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    filed_by_owner: Mapped[bool]
    """Whether the owner set its categories, so that a reading leaves them alone."""


class CategoryRow(Tracked, Base):
    __tablename__ = "categories"
    __table_args__ = (Index("ix_categories_user_change_number", "user_id", "change_number"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EntryCategoryRow(Base):
    """An entry is in a category. A change to this counts as a change to the entry.

    Deleting a category leaves these behind, so ignore those of a deleted one.
    """

    __tablename__ = "entry_categories"
    __table_args__ = (Index("ix_entry_categories_category_id", "category_id"),)

    entry_id: Mapped[UUID] = mapped_column(ForeignKey(EntryRow.id), primary_key=True)
    category_id: Mapped[UUID] = mapped_column(ForeignKey(CategoryRow.id), primary_key=True)


class ImageRow(Base):
    """An image's details. A change to this counts as a change to its entry.

    A removed one is only marked, so a late retry doesn't add it again.
    """

    __tablename__ = "images"
    __table_args__ = (Index("ix_images_entry_id", "entry_id"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    entry_id: Mapped[UUID] = mapped_column(ForeignKey(EntryRow.id))
    format: Mapped[ImageFormat] = mapped_column(text_enum(ImageFormat, "image_format"))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ActionRow(Tracked, Base):
    """A possible action found in an entry.

    From `title` on are the details of its task or reminder. Those that the other kind
    has are null.
    """

    __tablename__ = "actions"
    __table_args__ = (
        CheckConstraint("(kind = 'reminder') = (due_at IS NOT NULL)", name="ck_actions_due_at"),
        CheckConstraint("from_reading OR NOT added_without_asking", name="ck_actions_added"),
        Index("ix_actions_user_change_number", "user_id", "change_number"),
        Index("ix_actions_entry_id", "entry_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64))
    entry_id: Mapped[UUID] = mapped_column(ForeignKey(EntryRow.id))
    sentence: Mapped[str] = mapped_column(Text)
    status: Mapped[ActionStatus] = mapped_column(text_enum(ActionStatus, "action_status"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    from_reading: Mapped[bool]
    """Only these are replaced when the entry is read again."""
    added_without_asking: Mapped[bool]
    kind: Mapped[ActionKind] = mapped_column(text_enum(ActionKind, "action_kind"))
    title: Mapped[str] = mapped_column(String(200))
    duration_minutes: Mapped[int | None]
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    importance: Mapped[Importance | None] = mapped_column(
        text_enum(Importance, "action_importance")
    )
    activity: Mapped[str | None] = mapped_column(String(100))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)


class AddOnValueRow(Tracked, Base):
    """What one add-on holds for an entry (ADR 0013). The entry doesn't change with it."""

    __tablename__ = "add_on_values"
    __table_args__ = (Index("ix_add_on_values_user_change_number", "user_id", "change_number"),)

    entry_id: Mapped[UUID] = mapped_column(ForeignKey(EntryRow.id), primary_key=True)
    add_on: Mapped[str] = mapped_column(String(50), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64))
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)


class AddOnSwitchRow(Base):
    """The owner turned an add-on off, or on again. Without a row it is on."""

    __tablename__ = "add_on_switches"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    add_on: Mapped[str] = mapped_column(String(50), primary_key=True)
    is_on: Mapped[bool]
    change_number: Mapped[int] = mapped_column(BigInteger)


class CategorySuggestionRow(Tracked, Base):
    """A new category that a reading suggests. `category_id` is the one it became."""

    __tablename__ = "category_suggestions"
    __table_args__ = (
        CheckConstraint(
            "(status = 'accepted') = (category_id IS NOT NULL)",
            name="ck_category_suggestions_accepted",
        ),
        Index("ix_category_suggestions_user_change_number", "user_id", "change_number"),
        Index("ix_category_suggestions_entry_id", "entry_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64))
    entry_id: Mapped[UUID] = mapped_column(ForeignKey(EntryRow.id))
    name: Mapped[str] = mapped_column(String(50))
    status: Mapped[SuggestionStatus] = mapped_column(
        text_enum(SuggestionStatus, "suggestion_status")
    )
    category_id: Mapped[UUID | None] = mapped_column(ForeignKey(CategoryRow.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SettingsRow(Base):
    """What the owner has set for the journal. There is none until something is changed."""

    __tablename__ = "settings"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    always_ask: Mapped[bool]
    change_number: Mapped[int] = mapped_column(BigInteger)
