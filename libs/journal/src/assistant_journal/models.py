"""Tables in the `journal` schema. Only this package reads or writes them."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, MetaData, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from assistant_database.changes import ChangeCounter, Tracked
from assistant_database.columns import text_enum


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
