"""Create imported calendars and their events.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "calendars",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column(
            "source",
            sa.Enum(
                "file",
                "link",
                name="calendar_source",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("content", sa.LargeBinary(), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_until", sa.Date(), nullable=False),
        sa.Column("failure", sa.Text(), nullable=True),
        sa.Column("unreadable", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(link IS NOT NULL) = (source = 'link' AND deleted_at IS NULL)"
            " AND (content IS NOT NULL) = (source = 'file' AND deleted_at IS NULL)",
            name="ck_calendars_one_source",
        ),
        schema="planner",
    )
    op.create_table(
        "calendar_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("calendar_id", sa.Uuid(), sa.ForeignKey("planner.calendars.id"), nullable=False),
        sa.Column("uid", sa.Text(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_day", sa.Date(), nullable=True),
        sa.Column("last_day", sa.Date(), nullable=True),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(num_nonnulls(starts_at, ends_at) = 2 AND num_nonnulls(first_day, last_day) = 0"
            " AND ends_at >= starts_at)"
            " OR (num_nonnulls(first_day, last_day) = 2 AND num_nonnulls(starts_at, ends_at) = 0"
            " AND last_day >= first_day)",
            name="ck_calendar_events_times_or_days",
        ),
        schema="planner",
    )
    for table in ("calendars", "calendar_events"):
        op.create_index(
            f"ix_{table}_user_change_number", table, ["user_id", "change_number"], schema="planner"
        )
    op.create_index(
        "ix_calendar_events_calendar", "calendar_events", ["calendar_id"], schema="planner"
    )


def downgrade() -> None:
    op.drop_table("calendar_events", schema="planner")
    op.drop_table("calendars", schema="planner")
