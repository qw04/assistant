"""Create the history table and record what is known about existing reminders.

Existing rows keep only their latest state. For a reminder that was ever snoozed,
the original due time is lost, so it gets no "created" record; its snoozes are lost
too, except the latest one if nothing has happened since.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "history",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column(
            "reminder_id", sa.Uuid(), sa.ForeignKey("reminders.reminders.id"), nullable=False
        ),
        sa.Column(
            "action",
            sa.Enum(
                "created",
                "fired",
                "snoozed",
                "completed",
                "cancelled",
                name="history_action",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        schema="reminders",
    )
    op.create_index("ix_history_reminder_id", "history", ["reminder_id", "id"], schema="reminders")
    # A finished reminder is never updated again, so updated_at is when it finished.
    op.execute(
        """
        INSERT INTO reminders.history (reminder_id, action, occurred_at, due_at)
        SELECT reminder_id, action, occurred_at, due_at
        FROM (
            SELECT id AS reminder_id, 1 AS step, 'created' AS action, created_at AS occurred_at, due_at
            FROM reminders.reminders WHERE schedule_version = 0
            UNION ALL
            SELECT id, 2, 'snoozed', updated_at, due_at
            FROM reminders.reminders WHERE schedule_version > 0 AND status = 'scheduled'
            UNION ALL
            SELECT id, 2, 'fired', fired_at, due_at
            FROM reminders.reminders WHERE fired_at IS NOT NULL
            UNION ALL
            SELECT id, 3, status, updated_at, due_at
            FROM reminders.reminders WHERE status IN ('completed', 'cancelled')
        ) AS known
        ORDER BY reminder_id, step
        """
    )


def downgrade() -> None:
    op.drop_table("history", schema="reminders")
