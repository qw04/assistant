"""Create the owner's settings, and note which time zone each calendar was read in.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "settings",
        sa.Column("user_id", sa.String(64), primary_key=True),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("planning_hours", postgresql.JSONB(), nullable=False),
        sa.Column("break_minutes", sa.Integer(), nullable=False),
        sa.Column("min_block_minutes", sa.Integer(), nullable=False),
        sa.Column("max_block_minutes", sa.Integer(), nullable=False),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("break_minutes >= 0", name="ck_settings_break_not_negative"),
        sa.CheckConstraint(
            "min_block_minutes > 0 AND min_block_minutes <= max_block_minutes",
            name="ck_settings_block_lengths",
        ),
        schema="planner",
    )
    # Which zone these were read in isn't known, so an empty one makes them due.
    op.add_column(
        "calendars",
        sa.Column("timezone", sa.String(64), nullable=False, server_default=""),
        schema="planner",
    )
    op.alter_column("calendars", "timezone", server_default=None, schema="planner")


def downgrade() -> None:
    op.drop_column("calendars", "timezone", schema="planner")
    op.drop_table("settings", schema="planner")
